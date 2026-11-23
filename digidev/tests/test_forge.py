"""Source-control facts: what is set up, read from git and the tree, never from the network."""

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))

import facts


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=60)


@pytest.fixture
def repo(tmp_path):
    path = tmp_path / "repo"
    path.mkdir()
    git(path, "init", "-q", "-b", "main")
    git(path, "-c", "user.email=a@b.c", "-c", "user.name=a", "commit", "-q", "--allow-empty", "-m", "x")
    return path


@pytest.mark.parametrize(
    "url, where",
    [
        ("git@github.com:me/x.git", "github.com"),
        ("https://github.com/me/x.git", "github.com"),
        ("https://gitlab.com/me/x.git", "gitlab.com"),
        ("http://localhost:3000/me/x.git", "local network"),
        ("ssh://git@192.168.1.20:2222/me/x.git", "local network"),
        ("https://forge.home.arpa/me/x.git", "local network"),
        ("git@nas:me/x.git", "local network"),
        ("https://git.example.org/me/x.git", "other host"),
        ("/srv/git/x.git", "local path"),
        ("file:///srv/git/x.git", "local path"),
        ("../x.git", "local path"),
    ],
)
def test_where_a_remote_lives(url, where):
    assert facts.where(url) == where


def test_local_only_repo_has_no_remotes(repo):
    data = facts._forge_repo(repo)
    assert data["git"] is True
    assert data["remotes"] == []
    assert data["branch"] == "main"


def test_remotes_are_listed_and_visibility_is_never_guessed(repo):
    git(repo, "remote", "add", "origin", "git@github.com:me/x.git")
    git(repo, "remote", "add", "local", "http://localhost:3000/me/x.git")
    rows = {row["name"]: row for row in facts._forge_repo(repo)["remotes"]}
    assert rows["origin"]["where"] == "github.com"
    assert rows["local"]["where"] == "local network"
    assert all(row["visibility"] is None for row in rows.values())


def test_a_token_in_a_remote_url_never_reaches_the_report(repo):
    git(repo, "remote", "add", "origin", "https://me:ghp_SECRET123@github.com/me/x.git")
    text = facts.to_json(facts.forge(repo))
    assert "ghp_SECRET123" not in text
    assert "github.com/me/x.git" in text


def test_templates_ci_and_gate_are_reported(repo):
    (repo / ".forgejo").mkdir()
    (repo / ".forgejo" / "PULL_REQUEST_TEMPLATE.md").write_text("x")
    (repo / ".github" / "workflows").mkdir(parents=True)
    (repo / ".digidev").mkdir()
    (repo / ".digidev" / "gate.py").write_text("x")
    (repo / "Makefile").write_text("review-gate:\n\tpython3 .digidev/gate.py\n")
    data = facts._forge_repo(repo)
    assert data["templates"] == [".forgejo/PULL_REQUEST_TEMPLATE.md"]
    assert data["ci"] == [".github/workflows"]
    assert data["review_gate"] == {"vendored": True, "make_target": True}


def test_a_directory_with_no_git_is_the_none_shape(tmp_path):
    (tmp_path / "plain").mkdir()
    data = facts._forge_repo(tmp_path / "plain")
    assert data["exists"] is True and data["git"] is False and data["remotes"] == []


def test_a_missing_directory_is_a_fact_not_a_crash(tmp_path):
    assert facts._forge_repo(tmp_path / "nope")["exists"] is False


def test_forge_writes_nothing(repo):
    before = sorted(str(p) for p in repo.rglob("*"))
    facts.forge(repo)
    assert sorted(str(p) for p in repo.rglob("*")) == before


# ---------------------------------------------------------------------------
# Forgejo client (digidev/lib/forge.py)
# ---------------------------------------------------------------------------

import json as _json  # noqa: E402
import sys as _sys  # noqa: E402
import urllib.error as _urllib_error  # noqa: E402
from pathlib import Path as _Path  # noqa: E402

_ROOT = _Path(__file__).resolve().parents[1]
if str(_ROOT / "lib") not in _sys.path:
    _sys.path.insert(0, str(_ROOT / "lib"))

import forge as _forge  # noqa: E402


class _FakeTransport:
    def __init__(self, status=200, body=b""):
        self.status = status
        self.body = body
        self.calls = []

    def __call__(self, request, timeout):
        self.calls.append((request, timeout, getattr(request, "data", None)))
        return (self.status, self.body)


def _cfg(**kw):
    return _forge.ForgeConfig(base_url=kw.pop("base_url", "http://example.test"), **kw)


def test_forge_url_joining_with_and_without_slashes():
    for base, path, expected in [
        ("http://example.test/", "/foo/bar", "http://example.test/foo/bar"),
        ("http://example.test", "foo/bar", "http://example.test/foo/bar"),
        ("http://example.test/", "foo/bar", "http://example.test/foo/bar"),
        ("http://example.test", "/foo/bar", "http://example.test/foo/bar"),
    ]:
        t = _FakeTransport(200, b"{}")
        cfg = _forge.ForgeConfig(base_url=base, transport=t)
        _forge.api(cfg, "GET", path)
        assert t.calls[0][0].full_url == expected


def test_forge_auth_header_present_when_provider_returns_value():
    t = _FakeTransport(200, b"{}")
    cfg = _forge.ForgeConfig(base_url="http://example.test", token_provider=lambda: "  secret  ", transport=t)
    _forge.api(cfg, "GET", "/x")
    req = t.calls[0][0]
    assert req.headers.get("Authorization") == "token secret"


def test_forge_auth_header_absent_when_provider_returns_empty():
    t = _FakeTransport(200, b"{}")
    cfg = _forge.ForgeConfig(base_url="http://example.test", token_provider=lambda: "", transport=t)
    _forge.api(cfg, "GET", "/x")
    req = t.calls[0][0]
    assert "Authorization" not in req.headers


def test_forge_auth_header_absent_when_no_provider():
    t = _FakeTransport(200, b"{}")
    cfg = _forge.ForgeConfig(base_url="http://example.test", transport=t)
    _forge.api(cfg, "GET", "/x")
    req = t.calls[0][0]
    assert "Authorization" not in req.headers


def test_forge_json_body_encoding():
    t = _FakeTransport(201, b"{}")
    cfg = _forge.ForgeConfig(base_url="http://example.test", transport=t)
    payload = {"a": 1, "b": "two"}
    _forge.post(cfg, "/x", payload)
    req = t.calls[0][0]
    assert req.data == _json.dumps(payload).encode()
    assert req.headers.get("Content-type") == "application/json"
    assert req.method == "POST"


def test_forge_parsed_json():
    t = _FakeTransport(200, b'{"ok": true, "n": 7}')
    cfg = _forge.ForgeConfig(base_url="http://example.test", transport=t)
    status, data = _forge.api(cfg, "GET", "/x")
    assert status == 200
    assert data == {"ok": True, "n": 7}


def test_forge_empty_body_returns_none():
    t = _FakeTransport(204, b"")
    cfg = _forge.ForgeConfig(base_url="http://example.test", transport=t)
    status, data = _forge.api(cfg, "GET", "/x")
    assert status == 204
    assert data is None


def test_forge_non_json_body_returns_raw_string():
    t = _FakeTransport(200, b"not json at all")
    cfg = _forge.ForgeConfig(base_url="http://example.test", transport=t)
    status, data = _forge.api(cfg, "GET", "/x")
    assert status == 200
    assert data == "not json at all"


def test_forge_404_returns_status_not_raise():
    t = _FakeTransport(404, b'{"message": "not found"}')
    cfg = _forge.ForgeConfig(base_url="http://example.test", transport=t)
    status, data = _forge.api(cfg, "GET", "/x")
    assert status == 404
    assert data == {"message": "not found"}


def test_forge_urllib_error_raises_forge_error():
    def boom(request, timeout):
        raise _urllib_error.URLError("connection refused")

    cfg = _forge.ForgeConfig(base_url="http://example.test", transport=boom)
    try:
        _forge.api(cfg, "GET", "/x")
    except _forge.ForgeError as exc:
        assert exc.status == 0
        assert "transport:" in str(exc)
    else:
        raise AssertionError("expected ForgeError")


def test_forge_pull_state_extraction():
    body = _json.dumps({
        "state": "open",
        "merged": True,
        "merge_commit_sha": "abc123",
        "head": {"sha": "def456"},
    }).encode()
    t = _FakeTransport(200, body)
    cfg = _forge.ForgeConfig(base_url="http://example.test", transport=t)
    result = _forge.pull_state(cfg, "owner", "repo", 7)
    assert result == {
        "state": "open",
        "merged": True,
        "merge_commit_sha": "abc123",
        "head": "def456",
    }
    assert "/api/v1/repos/owner/repo/pulls/7" in t.calls[0][0].full_url


def test_forge_pull_state_missing_head():
    body = _json.dumps({"state": "closed", "merged": False, "merge_commit_sha": None}).encode()
    t = _FakeTransport(200, body)
    cfg = _forge.ForgeConfig(base_url="http://example.test", transport=t)
    result = _forge.pull_state(cfg, "o", "r", 1)
    assert result["head"] is None


def test_forge_pull_state_non_dict_raises():
    t = _FakeTransport(200, b"[]")
    cfg = _forge.ForgeConfig(base_url="http://example.test", transport=t)
    try:
        _forge.pull_state(cfg, "o", "r", 1)
    except _forge.ForgeError as exc:
        assert exc.status == 200
    else:
        raise AssertionError("expected ForgeError")


def test_forge_list_open_pulls_pagination_query():
    t = _FakeTransport(200, b"[]")
    cfg = _forge.ForgeConfig(base_url="http://example.test", transport=t)
    result = _forge.list_open_pulls(cfg, "o", "r", page=2, limit=10)
    assert result == []
    url = t.calls[0][0].full_url
    assert "state=open" in url
    assert "limit=10" in url
    assert "page=2" in url


def test_forge_list_open_pulls_empty_on_dict_body():
    t = _FakeTransport(200, b'{"foo": "bar"}')
    cfg = _forge.ForgeConfig(base_url="http://example.test", transport=t)
    assert _forge.list_open_pulls(cfg, "o", "r") == []


def test_forge_list_open_pulls_returns_list():
    body = _json.dumps([{"number": 1}, {"number": 2}]).encode()
    t = _FakeTransport(200, body)
    cfg = _forge.ForgeConfig(base_url="http://example.test", transport=t)
    result = _forge.list_open_pulls(cfg, "o", "r")
    assert result == [{"number": 1}, {"number": 2}]


def _config(transport=None, token=None, base="http://forge.example.test"):
    return _forge.ForgeConfig(base_url=base, token_provider=token, transport=transport)


def test_pull_paths_refuse_unsafe_segments():
    import pytest as _pytest

    calls = []

    class _Rec:
        def __call__(self, request, timeout):
            calls.append(request.full_url)
            return 200, b"{}"

    cfg = _config(transport=_Rec())
    for bad in ("acme/widgets", "acme?x=1", "..", "acme#frag", "", "acme .git"):
        with _pytest.raises(ValueError):
            _forge.pull_state(cfg, bad, "widgets", 1)
        with _pytest.raises(ValueError):
            _forge.list_open_pulls(cfg, "acme", bad, 1)
    assert calls == []


def test_non_bytes_transport_bodies_are_coerced():
    class _Str:
        def __call__(self, request, timeout):
            return 200, '{"ok": true}'

    class _None:
        def __call__(self, request, timeout):
            return 204, None

    assert _forge.get(_config(transport=_Str()), "/x") == (200, {"ok": True})
    assert _forge.get(_config(transport=_None()), "/x") == (204, None)
