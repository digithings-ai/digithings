"""Guard: every ``compose.ghcr.yml`` image is pinned ``:0.1.0`` and has a CI publish job (CHR-1094).

The self-deploy pull path (``infra/self-host/compose.ghcr.yml``) only works if
every image it names is actually published to GHCR under the moving ``0.1.0``
tag (releases stay 0.1.0 — never ``:latest``). This module fails when:

* ``infra/self-host/compose.ghcr.yml`` is missing (the original CHR-1094 root
  cause: the file was stranded in a worktree and never landed on the main line),
* any service image in it is not exactly ``ghcr.io/digithings-ai/<name>:0.1.0``
  (a ``:latest`` default, another tag, or an env-var interpolation that can
  resolve to anything),
* any named image has no publish job — a workflow job with ``packages: write``
  whose matrix pushes ``ghcr.io/digithings-ai/<name>`` with raw tag ``0.1.0``,
* a publish job leans on any secret other than ``GITHUB_TOKEN``, or forgets to
  force the package visibility to ``private``,
* a publish job names a Dockerfile that does not exist in the tree.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[2]
COMPOSE_GHCR = REPO_ROOT / "infra" / "self-host" / "compose.ghcr.yml"
WORKFLOWS_DIR = REPO_ROOT / ".github" / "workflows"

PINNED_TAG = "0.1.0"
PINNED_IMAGE_RE = re.compile(r"^ghcr\.io/digithings-ai/(?P<name>[a-z0-9][a-z0-9-]*):(?P<tag>[^@\s]+)$")
BARE_IMAGE_RE = re.compile(r"^ghcr\.io/digithings-ai/(?P<name>[a-z0-9][a-z0-9-]*)$")
SECRET_RE = re.compile(r"secrets\.([A-Z0-9_]+)")


class _ComposeLoader(yaml.SafeLoader):
    """SafeLoader that tolerates compose tags such as ``!reset``."""


def _compose_unknown_tag(loader: yaml.Loader, tag_suffix: str, node: yaml.Node) -> Any:
    return None


_ComposeLoader.add_multi_constructor("!", _compose_unknown_tag)


def _compose_images() -> dict[str, str]:
    """service name -> image string from compose.ghcr.yml (fail-closed if absent)."""
    assert COMPOSE_GHCR.is_file(), (
        f"missing {COMPOSE_GHCR.relative_to(REPO_ROOT)} — the GHCR pull path is dead "
        "without it (CHR-1094 root cause: the file was stranded in a worktree)"
    )
    data = yaml.load(COMPOSE_GHCR.read_text(encoding="utf-8"), Loader=_ComposeLoader) or {}
    services = data.get("services") or {}
    return {str(name): str(svc.get("image") or "") for name, svc in services.items() if isinstance(svc, dict)}


def _workflow_files() -> list[Path]:
    return sorted(WORKFLOWS_DIR.glob("*.yml")) + sorted(WORKFLOWS_DIR.glob("*.yaml"))


def _publish_jobs() -> list[tuple[Path, str, dict[str, Any]]]:
    """(workflow file, job name, job) for every job granted ``packages: write``."""
    found: list[tuple[Path, str, dict[str, Any]]] = []
    for wf in _workflow_files():
        doc = yaml.safe_load(wf.read_text(encoding="utf-8")) or {}
        if not isinstance(doc, dict):
            continue
        top_perms = doc.get("permissions") or {}
        for job_name, job in (doc.get("jobs") or {}).items():
            if not isinstance(job, dict):
                continue
            perms = job.get("permissions", top_perms)
            if isinstance(perms, dict) and perms.get("packages") == "write":
                found.append((wf, str(job_name), job))
    return found


def _job_text(job: dict[str, Any]) -> str:
    return yaml.safe_dump(job)


def _matrix_entries(job: dict[str, Any]) -> list[dict[str, Any]]:
    matrix = (job.get("strategy") or {}).get("matrix") or {}
    include = matrix.get("include") or []
    return [entry for entry in include if isinstance(entry, dict)]


def _published_images() -> dict[str, dict[str, str]]:
    """image name -> entry info, for publish jobs that push the pinned ``:0.1.0`` raw tag.

    A job that only pushes ``:latest`` (or any other tag) does not count as a
    publish job for the pinned self-deploy tag.
    """
    published: dict[str, dict[str, str]] = {}
    for wf, job_name, job in _publish_jobs():
        text = _job_text(job)
        if f"value={PINNED_TAG}" not in text or "value=latest" in text:
            continue
        for entry in _matrix_entries(job):
            match = BARE_IMAGE_RE.match(str(entry.get("image") or ""))
            if match:
                published[match.group("name")] = {
                    "dockerfile": str(entry.get("dockerfile") or ""),
                    "workflow": wf.name,
                    "job": job_name,
                }
    return published


def test_compose_ghcr_yml_exists() -> None:
    assert COMPOSE_GHCR.is_file(), f"missing {COMPOSE_GHCR}"


def test_every_compose_image_pinned_to_010() -> None:
    offenders = []
    for service, image in _compose_images().items():
        match = PINNED_IMAGE_RE.match(image)
        if not match or match.group("tag") != PINNED_TAG:
            offenders.append(f"{service}: {image!r} (must be ghcr.io/digithings-ai/<name>:{PINNED_TAG})")
    assert not offenders, "compose.ghcr.yml images must be pinned :0.1.0, never :latest —\n" + "\n".join(offenders)


def test_every_compose_image_has_a_publish_job() -> None:
    names = set()
    for image in _compose_images().values():
        match = PINNED_IMAGE_RE.match(image)
        if match:
            names.add(match.group("name"))
    published = _published_images()
    missing = sorted(names - set(published))
    assert not missing, (
        "compose.ghcr.yml images with no CI publish job (packages:write pushing "
        f":{PINNED_TAG}): {missing} — published: {sorted(published)}"
    )


def test_chr1094_images_digitrace_and_digibot_publish_first() -> None:
    """The two images pull-ghcr could not fetch (CHR-1094) head the publish matrix."""
    ordered: list[str] = []
    for _wf, _job_name, job in _publish_jobs():
        text = _job_text(job)
        if f"value={PINNED_TAG}" not in text or "value=latest" in text:
            continue
        for entry in _matrix_entries(job):
            match = BARE_IMAGE_RE.match(str(entry.get("image") or ""))
            if match:
                ordered.append(match.group("name"))
    assert ordered[:2] == ["digitrace", "digibot"], f"publish matrix must start with digitrace, digibot — got {ordered[:2]}"


def test_publish_jobs_use_github_token_only_and_private_packages() -> None:
    jobs = _publish_jobs()
    assert jobs, "no workflow job has packages:write — nothing publishes to GHCR"
    for wf, job_name, job in jobs:
        text = _job_text(job)
        secrets_used = set(SECRET_RE.findall(text))
        assert "GITHUB_TOKEN" in secrets_used, f"{wf.name}:{job_name} must authenticate with secrets.GITHUB_TOKEN"
        assert secrets_used <= {"GITHUB_TOKEN"}, (
            f"{wf.name}:{job_name} uses non-GITHUB_TOKEN secrets {sorted(secrets_used - {'GITHUB_TOKEN'})} — no new secrets allowed"
        )
        assert "ghcr.io" in text, f"{wf.name}:{job_name} must log into ghcr.io"
        assert "visibility" in text and "private" in text, (
            f"{wf.name}:{job_name} must force the GHCR package visibility to private"
        )


def test_publish_job_dockerfiles_exist() -> None:
    for name, entry in sorted(_published_images().items()):
        dockerfile = entry["dockerfile"]
        assert dockerfile, f"{name}: publish entry in {entry['workflow']}:{entry['job']} has no dockerfile"
        assert (REPO_ROOT / dockerfile).is_file(), (
            f"{name}: publish entry points at missing Dockerfile {dockerfile}"
        )
