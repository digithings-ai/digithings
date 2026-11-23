"""Opt-in reviewer module over the Forgejo port.

Everything is injected: the base URL, a token provider, the bot login, the
required status contexts, and an optional transport. There is no approval or
merge policy baked in beyond the guards documented on each function; the caller
decides when to approve or merge.
"""

from __future__ import annotations

import typing
from dataclasses import dataclass

import forge


class ReviewError(Exception):
    """Raised when a review or merge action cannot be performed."""

    def __init__(self, status: int, message: str = "") -> None:
        super().__init__(message)
        self.status = status
        self.message = message


@dataclass(frozen=True)
class ReviewerConfig:
    """Configuration for the reviewer module."""

    base_url: str
    token_provider: typing.Callable[[], str] | None = None
    bot_login: str = ""
    required_contexts: tuple[str, ...] = ()
    timeout: float = 20.0
    transport: typing.Callable | None = None

    @property
    def forge_config(self) -> "forge.ForgeConfig":
        return forge.ForgeConfig(
            base_url=self.base_url,
            token_provider=self.token_provider,
            timeout=self.timeout,
            transport=self.transport,
        )


def _owner_repo_segment(name: str, value: object) -> str:
    return forge._segment(name, value)


def pull(config: ReviewerConfig, owner: str, repo: str, number: int) -> dict:
    """Fetch one pull request and return its normalised state."""
    o = _owner_repo_segment("owner", owner)
    r = _owner_repo_segment("repo", repo)
    status, data = forge.get(
        config.forge_config,
        f"/api/v1/repos/{o}/{r}/pulls/{int(number)}",
    )
    if status >= 400:
        message = data.get("message") if isinstance(data, dict) else str(data)
        raise ReviewError(status, message if message else f"HTTP {status}")
    if not isinstance(data, dict):
        raise ReviewError(status, "pull response is not an object")

    head = data.get("head")
    if isinstance(head, dict):
        if "sha" in head:
            head = head.get("sha")
        elif "ref" in head:
            head = head.get("ref")
    base = data.get("base")
    if isinstance(base, dict):
        if "ref" in base:
            base = base.get("ref")
        elif "sha" in base:
            base = base.get("sha")
        else:
            base = base.get("label", base)

    return {
        "state": data.get("state"),
        "merged": bool(data.get("merged")),
        "merge_commit_sha": data.get("merge_commit_sha"),
        "head": head,
        "base": base,
    }


def reviews(config: ReviewerConfig, owner: str, repo: str, number: int) -> list:
    """List reviews for one pull request."""
    o = _owner_repo_segment("owner", owner)
    r = _owner_repo_segment("repo", repo)
    _status, data = forge.get(
        config.forge_config,
        f"/api/v1/repos/{o}/{r}/pulls/{int(number)}/reviews",
    )
    if not isinstance(data, list):
        return []
    return data


def statuses(config: ReviewerConfig, owner: str, repo: str, head: object) -> dict:
    """Fetch combined commit status for ``head``."""
    o = _owner_repo_segment("owner", owner)
    r = _owner_repo_segment("repo", repo)
    status, data = forge.get(
        config.forge_config,
        f"/api/v1/repos/{o}/{r}/commits/{head}/status",
    )
    if status >= 400:
        message = data.get("message") if isinstance(data, dict) else str(data)
        raise ReviewError(status, message if message else f"HTTP {status}")
    if not isinstance(data, dict):
        raise ReviewError(status, "status document is not an object")
    raw_statuses = data.get("statuses")
    if not isinstance(raw_statuses, list):
        raise ReviewError(status, "status list is missing or not a list")
    normalised = []
    for item in raw_statuses:
        if not isinstance(item, dict):
            raise ReviewError(status, "status entry is not an object")
        normalised.append({"context": item.get("context"), "state": item.get("state")})
    return {"state": data.get("state"), "statuses": normalised}


def preflight(config: ReviewerConfig, owner: str, repo: str, number: int) -> dict:
    """Gather pull + reviews + statuses and compute approval/check state."""
    pr = pull(config, owner, repo, number)
    revs = reviews(config, owner, repo, number)
    head = pr["head"]
    st = statuses(config, owner, repo, head)

    bot_login = config.bot_login
    if not bot_login:
        raise ReviewError(400, "approval identity is not configured (bot_login)")
    approved = False
    for review in revs:
        if not isinstance(review, dict):
            continue
        if review.get("state") != "APPROVED":
            continue
        if review.get("dismissed"):
            continue
        user = review.get("user")
        user = user if isinstance(user, dict) else {}
        login = user.get("login")
        if bot_login and login != bot_login:
            continue
        commit_id = review.get("commit_id")
        if commit_id not in (None, "", head):
            continue
        approved = True
        break

    missing_contexts = [
        c for c in config.required_contexts
        if not any(
            isinstance(s, dict)
            and s.get("context") == c
            and s.get("state") == "success"
            for s in st["statuses"]
        )
    ]

    failed_checks = [
        s for s in st["statuses"]
        if isinstance(s, dict) and s.get("state") in ("failure", "error")
    ]
    checks_ok = not missing_contexts and not failed_checks

    reasons: list[str] = []
    if not approved:
        reasons.append(f"no approval from {bot_login} on this head")
    for c in missing_contexts:
        reasons.append(f"missing required context: {c}")
    for s in failed_checks:
        reasons.append(f"check failed: {s.get('context')}")

    return {
        "head": head,
        "state": pr["state"],
        "merged": pr["merged"],
        "approved": approved,
        "checks_ok": checks_ok,
        "missing_contexts": missing_contexts,
        "reasons": reasons,
    }


def approve(
    config: ReviewerConfig,
    owner: str,
    repo: str,
    number: int,
    head: object,
    body: str = "",
) -> dict:
    """Post an approval review pinned to ``head``."""
    pr = pull(config, owner, repo, number)
    live = pr["head"]
    if live != head:
        raise ReviewError(409, f"head moved: {live} != {head}")

    o = _owner_repo_segment("owner", owner)
    r = _owner_repo_segment("repo", repo)
    status, data = forge.post(
        config.forge_config,
        f"/api/v1/repos/{o}/{r}/pulls/{int(number)}/reviews",
        {"event": "APPROVED", "body": body, "commit_id": head},
    )
    if status >= 400:
        message = data.get("message") if isinstance(data, dict) else str(data)
        raise ReviewError(status, message if message else f"HTTP {status}")
    return {"status": status, "posted": True, "head": head}


def merge(
    config: ReviewerConfig,
    owner: str,
    repo: str,
    number: int,
    head: object,
    dry_run: bool = True,
) -> dict:
    """Merge (or dry-run) a pull request after preflight guards."""
    pf = preflight(config, owner, repo, number)
    if (pf["head"] or "") != (head or ""):
        raise ReviewError(409, f"head moved: live {pf['head']} != {head}")
    reasons = list(pf["reasons"])
    if pf["state"] != "open":
        reasons.append(f"pull state is {pf['state']}, not open")
    if pf["merged"]:
        reasons.append("pull already merged")

    refused = (
        not pf["approved"]
        or not pf["checks_ok"]
        or pf["state"] != "open"
        or pf["merged"]
    )
    if refused:
        raise ReviewError(409, "; ".join(reasons))

    if dry_run:
        return {"would_merge": True, "head": head, "reasons": []}

    o = _owner_repo_segment("owner", owner)
    r = _owner_repo_segment("repo", repo)
    status, data = forge.post(
        config.forge_config,
        f"/api/v1/repos/{o}/{r}/pulls/{int(number)}/merge",
        {
            "Do": "merge",
            "delete_branch_after_merge": False,
            "force_merge": False,
            "head_commit_id": head,
        },
    )
    if status >= 400:
        message = data.get("message") if isinstance(data, dict) else str(data)
        raise ReviewError(status, message if message else f"HTTP {status}")
    return {"merged": True, "status": status, "head": head}
