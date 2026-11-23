import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "lib") not in sys.path:
    sys.path.insert(0, str(_ROOT / "lib"))

import reviewer  # noqa: E402


def _cfg(transport, bot_login="", required=(), base="http://example.test"):
    return reviewer.ReviewerConfig(
        base_url=base,
        bot_login=bot_login,
        required_contexts=tuple(required),
        transport=transport,
    )


class _Router:
    """Routes by URL path substring; records (method, url, headers, body)."""

    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def __call__(self, request, timeout):
        body = getattr(request, "data", None)
        self.calls.append(
            (request.method, request.full_url, dict(request.headers), body)
        )
        for key, (status, payload) in sorted(self.routes.items(), key=lambda kv: len(kv[0]), reverse=True):
            if key in request.full_url:
                if isinstance(payload, (dict, list)):
                    return status, json.dumps(payload).encode()
                if payload is None:
                    return status, b""
                return status, payload if isinstance(payload, (bytes, bytearray)) else str(payload).encode()
        return 404, b'{"message":"not found"}'


def _pull_body(state="open", merged=False, head="head1", base="main", msha=None):
    return {
        "state": state,
        "merged": merged,
        "merge_commit_sha": msha,
        "head": {"sha": head},
        "base": {"ref": base, "sha": "base0"},
    }


def _review(state="APPROVED", login="bot", dismissed=False, commit_id="head1"):
    return {
        "state": state,
        "user": {"login": login},
        "dismissed": dismissed,
        "commit_id": commit_id,
    }


def _status_body(state="success", statuses=None):
    if statuses is None:
        statuses = [{"context": "ci", "state": state}]
    return {"state": state, "statuses": statuses}


def test_config_forge_config():
    t = _Router({})
    cfg = _cfg(t, bot_login="bot")
    fc = cfg.forge_config
    assert fc.base_url == "http://example.test"
    assert fc.transport is t


def test_pull_basic():
    t = _Router({"/pulls/7": (200, _pull_body())})
    cfg = _cfg(t)
    res = reviewer.pull(cfg, "o", "r", 7)
    assert res == {
        "state": "open",
        "merged": False,
        "merge_commit_sha": None,
        "head": "head1",
        "base": "main",
    }


def test_pull_non_dict_raises():
    t = _Router({"/pulls/7": (200, [])})
    cfg = _cfg(t)
    try:
        reviewer.pull(cfg, "o", "r", 7)
    except reviewer.ReviewError as exc:
        assert exc.status == 200
    else:
        raise AssertionError("expected ReviewError")


def test_reviews_list():
    t = _Router({"/pulls/7/reviews": (200, [_review()])})
    cfg = _cfg(t)
    assert reviewer.reviews(cfg, "o", "r", 7) == [_review()]


def test_reviews_non_list_empty():
    t = _Router({"/pulls/7/reviews": (200, {"x": 1})})
    cfg = _cfg(t)
    assert reviewer.reviews(cfg, "o", "r", 7) == []


def test_statuses_basic():
    t = _Router({"/commits/head1/status": (200, _status_body())})
    cfg = _cfg(t)
    res = reviewer.statuses(cfg, "o", "r", "head1")
    assert res == {"state": "success", "statuses": [{"context": "ci", "state": "success"}]}


def test_statuses_non_dict_fails_closed():
    import pytest as _pytest

    t = _Router({"/commits/head1/status": (200, "nope")})
    cfg = _cfg(t)
    with _pytest.raises(reviewer.ReviewError):
        reviewer.statuses(cfg, "o", "r", "head1")


def test_preflight_approved():
    t = _Router({
        "/pulls/7": (200, _pull_body()),
        "/pulls/7/reviews": (200, [_review()]),
        "/commits/head1/status": (200, _status_body()),
    })
    cfg = _cfg(t, bot_login="bot", required=("ci",))
    pf = reviewer.preflight(cfg, "o", "r", 7)
    assert pf["approved"] is True
    assert pf["checks_ok"] is True
    assert pf["missing_contexts"] == []
    assert pf["reasons"] == []


def test_preflight_dismissed():
    t = _Router({
        "/pulls/7": (200, _pull_body()),
        "/pulls/7/reviews": (200, [_review(dismissed=True)]),
        "/commits/head1/status": (200, _status_body()),
    })
    cfg = _cfg(t, bot_login="bot")
    pf = reviewer.preflight(cfg, "o", "r", 7)
    assert pf["approved"] is False
    assert "no approval from bot on this head" in pf["reasons"]


def test_preflight_other_head():
    t = _Router({
        "/pulls/7": (200, _pull_body()),
        "/pulls/7/reviews": (200, [_review(commit_id="other")]),
        "/commits/head1/status": (200, _status_body()),
    })
    cfg = _cfg(t, bot_login="bot")
    pf = reviewer.preflight(cfg, "o", "r", 7)
    assert pf["approved"] is False


def test_preflight_bot_mismatch():
    t = _Router({
        "/pulls/7": (200, _pull_body()),
        "/pulls/7/reviews": (200, [_review(login="other")]),
        "/commits/head1/status": (200, _status_body()),
    })
    cfg = _cfg(t, bot_login="bot")
    pf = reviewer.preflight(cfg, "o", "r", 7)
    assert pf["approved"] is False


def test_preflight_missing_context():
    t = _Router({
        "/pulls/7": (200, _pull_body()),
        "/pulls/7/reviews": (200, [_review()]),
        "/commits/head1/status": (200, _status_body(statuses=[{"context": "ci", "state": "pending"}])),
    })
    cfg = _cfg(t, bot_login="bot", required=("ci", "extra"))
    pf = reviewer.preflight(cfg, "o", "r", 7)
    assert pf["checks_ok"] is False
    assert "ci" in pf["missing_contexts"]
    assert "extra" in pf["missing_contexts"]


def test_preflight_failed_check():
    t = _Router({
        "/pulls/7": (200, _pull_body()),
        "/pulls/7/reviews": (200, [_review()]),
        "/commits/head1/status": (200, _status_body(statuses=[{"context": "ci", "state": "failure"}])),
    })
    cfg = _cfg(t, bot_login="bot", required=("ci",))
    # ci failed -> also missing because no success
    pf = reviewer.preflight(cfg, "o", "r", 7)
    assert pf["checks_ok"] is False
    assert any("check failed: ci" in r for r in pf["reasons"])


def test_approve_head_moved_no_post():
    t = _Router({
        "/pulls/7": (200, _pull_body(head="livehead")),
        "/pulls/7/reviews": (200, []),
    })
    cfg = _cfg(t, bot_login="bot")
    try:
        reviewer.approve(cfg, "o", "r", 7, "head1", body="lgtm")
    except reviewer.ReviewError as exc:
        assert exc.status == 409
    else:
        raise AssertionError("expected ReviewError")
    posts = [c for c in t.calls if c[0] == "POST"]
    assert posts == []


def test_approve_payload():
    t = _Router({
        "/pulls/7": (200, _pull_body(head="head1")),
        "/pulls/7/reviews": (200, []),
    })
    # make POST route return 200
    t.routes["/pulls/7/reviews"] = (200, {"id": 1})
    cfg = _cfg(t, bot_login="bot")
    res = reviewer.approve(cfg, "o", "r", 7, "head1", body="lgtm")
    assert res == {"status": 200, "posted": True, "head": "head1"}
    posts = [c for c in t.calls if c[0] == "POST"]
    assert len(posts) == 1
    method, url, headers, body = posts[0]
    assert "/pulls/7/reviews" in url
    assert json.loads(body) == {"event": "APPROVED", "body": "lgtm", "commit_id": "head1"}


def test_merge_refuses_unapproved():
    t = _Router({
        "/pulls/7": (200, _pull_body()),
        "/pulls/7/reviews": (200, []),
        "/commits/head1/status": (200, _status_body()),
    })
    cfg = _cfg(t, bot_login="bot", required=("ci",))
    # reviews empty -> unapproved; but statuses ok
    try:
        reviewer.merge(cfg, "o", "r", 7, "head1", dry_run=True)
    except reviewer.ReviewError:
        pass
    else:
        raise AssertionError("expected ReviewError")


def test_merge_refuses_checks_fail():
    t = _Router({
        "/pulls/7": (200, _pull_body()),
        "/pulls/7/reviews": (200, [_review()]),
        "/commits/head1/status": (200, _status_body(statuses=[{"context": "ci", "state": "failure"}])),
    })
    cfg = _cfg(t, bot_login="bot", required=("ci",))
    try:
        reviewer.merge(cfg, "o", "r", 7, "head1", dry_run=True)
    except reviewer.ReviewError:
        pass
    else:
        raise AssertionError("expected ReviewError")


def test_merge_refuses_closed():
    t = _Router({
        "/pulls/7": (200, _pull_body(state="closed")),
        "/pulls/7/reviews": (200, [_review()]),
        "/commits/head1/status": (200, _status_body()),
    })
    cfg = _cfg(t, bot_login="bot")
    try:
        reviewer.merge(cfg, "o", "r", 7, "head1", dry_run=True)
    except reviewer.ReviewError:
        pass
    else:
        raise AssertionError("expected ReviewError")


def test_merge_refuses_merged():
    t = _Router({
        "/pulls/7": (200, _pull_body(merged=True)),
        "/pulls/7/reviews": (200, [_review()]),
        "/commits/head1/status": (200, _status_body()),
    })
    cfg = _cfg(t, bot_login="bot")
    try:
        reviewer.merge(cfg, "o", "r", 7, "head1", dry_run=True)
    except reviewer.ReviewError:
        pass
    else:
        raise AssertionError("expected ReviewError")


def test_merge_dry_run_no_post():
    t = _Router({
        "/pulls/7": (200, _pull_body()),
        "/pulls/7/reviews": (200, [_review()]),
        "/commits/head1/status": (200, _status_body()),
    })
    cfg = _cfg(t, bot_login="bot")
    res = reviewer.merge(cfg, "o", "r", 7, "head1", dry_run=True)
    assert res == {"would_merge": True, "head": "head1", "reasons": []}
    posts = [c for c in t.calls if c[0] == "POST"]
    assert posts == []


def test_merge_real_posts_exact_body():
    t = _Router({
        "/pulls/7": (200, _pull_body()),
        "/pulls/7/reviews": (200, [_review()]),
        "/commits/head1/status": (200, _status_body()),
    })
    t.routes["/pulls/7/merge"] = (200, {"merged": True})
    cfg = _cfg(t, bot_login="bot")
    res = reviewer.merge(cfg, "o", "r", 7, "head1", dry_run=False)
    assert res == {"merged": True, "status": 200, "head": "head1"}
    posts = [c for c in t.calls if c[0] == "POST" and "/merge" in c[1]]
    assert len(posts) == 1
    method, url, headers, body = posts[0]
    assert json.loads(body) == {
        "Do": "merge",
        "delete_branch_after_merge": False,
        "force_merge": False,
        "head_commit_id": "head1",
    }


def test_review_error_http_500():
    t = _Router({"/pulls/7": (500, "boom")})
    cfg = _cfg(t)
    try:
        reviewer.pull(cfg, "o", "r", 7)
    except reviewer.ReviewError as exc:
        assert exc.status == 500
    else:
        raise AssertionError("expected ReviewError")



def test_merge_refuses_a_stale_head_even_on_dry_run():
    import pytest as _pytest

    t = _Router({
        "/pulls/7/reviews": (200, [_review(commit_id="livehead")]),
        "/commits/livehead/status": (200, _status_body()),
        "/pulls/7": (200, _pull_body(head="livehead")),
    })
    cfg = _cfg(t, bot_login="bot")
    for dry in (True, False):
        with _pytest.raises(reviewer.ReviewError) as err:
            reviewer.merge(cfg, "o", "r", 7, "stalehead", dry_run=dry)
        assert err.value.status == 409 and "head moved" in str(err.value)
    assert not [c for c in t.calls if c[0] == "POST"]


def test_preflight_requires_a_configured_approval_identity():
    import pytest as _pytest

    t = _Router({
        "/pulls/7/reviews": (200, [_review()]),
        "/commits/head1/status": (200, _status_body()),
        "/pulls/7": (200, _pull_body()),
    })
    cfg = _cfg(t)
    with _pytest.raises(reviewer.ReviewError) as err:
        reviewer.preflight(cfg, "o", "r", 7)
    assert err.value.status == 400 and "bot_login" in str(err.value)


def test_statuses_fail_closed_on_http_error_and_malformed_entries():
    import pytest as _pytest

    for status, payload in ((500, b'{"message": "nope"}'), (200, "[]"), (200, {"statuses": [1]})):
        t = _Router({"/status": (status, payload)})
        cfg = _cfg(t)
        with _pytest.raises(reviewer.ReviewError):
            reviewer.statuses(cfg, "o", "r", "h1")
