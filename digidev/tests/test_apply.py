"""apply and undo on the git store. Every test gets its own $HOME, so ~/.digidev is fresh.

The invariants: nothing is written without a dry run of exactly this plan; every
run is a `pre` and a `run` commit; undo restores from `pre`, never clobbers a file
that changed since `run`, and nothing that looks like a credential is mirrored.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))

import actions  # noqa: E402
import store  # noqa: E402


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    path = tmp_path / "home"
    (path / "Code" / "repo").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(path))
    monkeypatch.delenv("DIGIDEV_HOME", raising=False)
    return path


@pytest.fixture
def repo(home):
    return home / "Code" / "repo"


def plan(tmp_path, *items, dry=True):
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(list(items)), encoding="utf-8")
    if dry:
        actions.dry_run(path)
    return path


def write(path, content, why="because"):
    return {"type": "write", "path": str(path), "content": content, "why": why}


def move(source, destination, why="because"):
    return {"type": "move", "from": str(source), "to": str(destination), "why": why}


def log():
    return [row[3] for row in store.history()]


def refused(items, match):
    with pytest.raises(actions.ActionError, match=match):
        actions.validate(items)


class TestValidation:
    def test_a_path_outside_home_is_refused(self, tmp_path):
        refused([write(tmp_path / "elsewhere.md", "x")], "not inside \\$HOME")

    def test_the_store_is_off_limits(self, home):
        refused([write(home / ".digidev" / "x.md", "x")], "digidev's own state")

    def test_a_relative_or_unnormalised_path_is_refused(self, repo):
        refused([write("Code/repo/a.md", "x")], "absolute, normalised")
        refused([write(f"{repo}/../repo/a.md", "x")], "absolute, normalised")
        refused([move(repo / "a\nMove: /x", repo / "b")], "control characters")

    def test_a_trailing_slash_write_is_refused(self, repo):
        """normpath('/x/') == '/x' == '/x/'.rstrip('/') — the old check let this through."""
        target = str(repo / "AGENTS.md") + "/"
        refused([write(target, "# overwritten\n")], "absolute, normalised")
        (repo / "AGENTS.md").write_text("# keep\n", encoding="utf-8")
        with pytest.raises(actions.ActionError, match="absolute, normalised"):
            actions.validate([write(target, "# overwritten\n")])
        assert (repo / "AGENTS.md").read_text(encoding="utf-8") == "# keep\n"

    def test_global_config_and_login_files_are_refused(self, home):
        refused([write(home / ".zshrc", "x")], "login file")
        refused([write(home / ".ssh" / "config", "x")], "login file")
        refused([write(home / ".SSH" / "authorized_keys", "x")], "login file")
        refused([write(home / ".ZSHRC", "x")], "login file")
        refused([write(home / ".claude" / "settings.json", "x")], "login file")

    def test_never_writes_through_a_symlink(self, home, tmp_path, repo):
        (tmp_path / "real").mkdir()
        (repo / "linked").symlink_to(tmp_path / "real")
        refused([write(repo / "linked" / "a.md", "x")], "symlink")
        (repo / "file.md").symlink_to(tmp_path / "real" / "f.md")
        refused([write(repo / "file.md", "x")], "symlink")
        (tmp_path / "real" / "dir").mkdir()
        refused([move(repo / "linked" / "dir", repo / "moved")], "symlinked directory")

    def test_over_256_kb_is_refused_both_ways(self, repo):
        refused([write(repo / "big.md", "x" * (256 * 1024 + 1))], "over 256 KB")
        (repo / "huge.md").write_bytes(b"x" * (256 * 1024 + 1))
        refused([write(repo / "huge.md", "small")], "will not be mirrored")

    def test_a_credential_is_never_written_or_mirrored(self, repo):
        refused([write(repo / ".env", "API_KEY=sk-live-123\n")], "secrets")
        server = {"mcpServers": {"x": {"command": "x", "env": {"GITHUB_TOKEN": "ghp_abc"}}}}
        refused([write(repo / ".mcp.json", json.dumps(server))], "mcp")
        (repo / "config.yml").write_text("password: hunter2\n", encoding="utf-8")
        refused([write(repo / "config.yml", "name: x\n")], "credential would be copied")
        refused([write(repo / "key.pem", "-----BEGIN RSA PRIVATE KEY-----\nMII\n")], "PEM")
        refused([write(repo / "cfg.yml", "url: https://user:s3cret@host/x\n")], "userinfo")
        refused([write(repo / ".npmrc", "//registry.npmjs.org/:_authToken=npm_live_abc\n")], "secrets")
        refused([write(repo / "hdr.json", json.dumps({"headers": {"Authorization": "Bearer ghp_abc"}}))], "credential")

    def test_prose_about_tokens_and_references_are_not_credentials(self, repo):
        server = {"mcpServers": {"x": {"env": {"GITHUB_TOKEN": "${GITHUB_TOKEN}"}}}}
        assert actions.validate([
            write(repo / "AGENTS.md", "Never paste a token: use the vault.\n"),
            write(repo / ".mcp.json", json.dumps(server)),
        ])

    def test_overlapping_actions_are_refused(self, repo):
        (repo / "a").mkdir()
        refused([write(repo / "x.md", "1"), write(repo / "x.md", "2")], "same write path")
        refused([write(repo / "a" / "f.md", "1"), move(repo / "a", repo / "b")], "overlaps the source")
        refused([move(repo / "a", repo / "a" / "inner")], "inside it")
        refused([move(repo / "a", repo / "b"), move(repo / "a", repo / "c")], "same source")

    def test_every_action_needs_a_reason_and_a_known_type(self, repo):
        refused([write(repo / "x.md", "1", why=" ")], "no reason")
        refused([{"type": "delete", "from": str(repo), "why": "x"}], "unknown type")

    def test_an_archive_names_no_destination(self, repo):
        refused([{"type": "archive", "from": str(repo), "to": str(repo) + "2", "why": "x"}], "no destination")

    def test_the_working_mode_is_one_of_two(self):
        refused([{"type": "answer", "name": "working_mode", "value": "solo", "why": "x"}], "orchestrator")


class TestDryRunIsTheConsent:
    def test_apply_without_a_dry_run_writes_nothing(self, tmp_path, repo):
        path = plan(tmp_path, write(repo / "a.md", "x"), dry=False)
        with pytest.raises(actions.ActionError, match="never dry-run"):
            actions.apply(path)
        assert not (repo / "a.md").exists()

    def test_a_plan_edited_after_its_dry_run_is_refused(self, tmp_path, repo):
        path = plan(tmp_path, write(repo / "a.md", "shown"))
        data = json.loads(path.read_text())
        data["actions"][0]["content"] = "not shown"
        path.write_text(json.dumps(data))
        with pytest.raises(actions.ActionError, match="changed since its dry run"):
            actions.apply(path)

    def test_a_target_edited_after_the_dry_run_is_refused(self, tmp_path, repo):
        path = plan(tmp_path, write(repo / "a.md", "new"))
        (repo / "a.md").write_text("appeared", encoding="utf-8")
        with pytest.raises(actions.ActionError, match="changed since the dry run"):
            actions.apply(path)
        assert (repo / "a.md").read_text() == "appeared"

    def test_the_diffstat_is_one_line_per_action(self, tmp_path, repo):
        (repo / "a.md").write_text("one\ntwo\n", encoding="utf-8")
        (repo / "old").mkdir()
        lines = actions.dry_run(plan(tmp_path, write(repo / "a.md", "one\nthree\nfour\n"),
                                     move(repo / "old", repo / "new"),
                                     {"type": "answer", "name": "working_mode", "value": "threads", "why": "asked"},
                                     dry=False))
        assert lines == [
            "write ~/Code/repo/a.md  +2 -1",
            "move ~/Code/repo/old -> ~/Code/repo/new",
            "answer working_mode = threads",
        ]

    def test_the_same_plan_cannot_be_applied_twice(self, tmp_path, repo):
        path = plan(tmp_path, write(repo / "a.md", "x"))
        actions.apply(path)
        with pytest.raises(actions.ActionError, match="changed since the dry run"):
            actions.apply(path)


class TestApply:
    def test_a_run_is_a_pre_and_a_run_commit_and_the_mirror_holds_both(self, tmp_path, repo):
        (repo / "a.md").write_text("old\n", encoding="utf-8")
        run = actions.apply(plan(tmp_path, write(repo / "a.md", "new\n")))
        assert [body.split("\n")[0] for body in log()] == [f"run {run}", f"pre {run}", "init"]
        row = store.find(run)
        assert store.blob(row["pre"], repo / "a.md") == b"old\n"
        assert store.blob(row["run_commit"], repo / "a.md") == b"new\n"
        assert f"Mode: {repo / 'a.md'} {(repo / 'a.md').stat().st_mode & 0o777:04o}" in log()[0]
        assert (store.home() / "files" / "Code" / "repo" / "a.md").read_text() == "new\n"

    def test_git_ignores_the_developers_signing_and_hooks(self, tmp_path, home, repo):
        hook = home / "hooks"
        hook.mkdir()
        (hook / "pre-commit").write_text("#!/bin/sh\nexit 1\n")
        (hook / "pre-commit").chmod(0o755)
        (home / ".gitconfig").write_text(f"[commit]\n\tgpgsign = true\n[core]\n\thooksPath = {hook}\n")
        assert actions.apply(plan(tmp_path, write(repo / "a.md", "x")))

    def test_git_dir_env_does_not_redirect_the_store(self, tmp_path, home, repo, monkeypatch):
        """GIT_DIR pointed at a user repo must not receive digidev's store commits."""
        user = home / "Code" / "user-repo"
        user.mkdir(parents=True)
        subprocess.run(["git", "init", "-q"], cwd=user, check=True)
        subprocess.run(
            ["git", "-C", str(user), "-c", "user.name=t", "-c", "user.email=t@t",
             "commit", "-q", "--allow-empty", "-m", "init"],
            check=True,
        )
        monkeypatch.setenv("GIT_DIR", str(user / ".git"))
        monkeypatch.setenv("GIT_WORK_TREE", str(user))
        actions.apply(plan(tmp_path, write(repo / "a.md", "x")))
        assert (store.home() / "files" / "Code" / "repo" / "a.md").read_text() == "x"
        log = subprocess.run(
            ["git", "-C", str(user), "log", "--format=%s"],
            capture_output=True, text=True, check=True,
        )
        assert log.stdout.strip() == "init"
        assert not any(line.startswith(("pre ", "run ")) for line in log.stdout.splitlines())

    def test_an_archive_goes_to_the_store_and_comes_back(self, tmp_path, repo):
        (repo / "scratch").mkdir()
        (repo / "scratch" / "f").write_text("keep me")
        run = actions.apply(plan(tmp_path, {"type": "archive", "from": str(repo / "scratch"), "why": "x"}))
        assert (store.archive_dir(run) / "Code" / "repo" / "scratch" / "f").read_text() == "keep me"
        assert not (repo / "scratch").exists()
        actions.undo()
        assert (repo / "scratch" / "f").read_text() == "keep me"

    def test_a_run_that_stops_part_way_is_recorded_and_undoable(self, tmp_path, repo, monkeypatch):
        real = actions._perform

        def flaky(action, run, done, created):
            if action["path"].endswith("b.md"):
                raise OSError("disk full")
            real(action, run, done, created)

        monkeypatch.setattr(actions, "_perform", flaky)
        with pytest.raises(actions.ActionError, match="stopped part way"):
            actions.apply(plan(tmp_path, write(repo / "a.md", "a"), write(repo / "b.md", "b")))
        assert "Stopped: disk full" in log()[0]
        monkeypatch.setattr(actions, "_perform", real)
        assert actions.undo()["archived"] == [str(repo / "a.md")]

    def test_a_crashed_run_blocks_the_next_and_undo_recovers_it(self, tmp_path, repo, monkeypatch):
        (repo / "a.md").write_text("old")
        real = actions._perform

        def crash(action, run, done, created):
            real(action, run, done, created)
            raise KeyboardInterrupt

        monkeypatch.setattr(actions, "_perform", crash)
        with pytest.raises(KeyboardInterrupt):
            actions.apply(plan(tmp_path, write(repo / "a.md", "new")))
        monkeypatch.setattr(actions, "_perform", real)
        assert store.runs()[0]["state"] == "crashed"
        with pytest.raises(actions.ActionError, match="crashed"):
            actions.apply(plan(tmp_path, write(repo / "b.md", "b")))
        assert actions.undo()["restored"] == [str(repo / "a.md")]
        assert (repo / "a.md").read_text() == "old"


class TestUndo:
    def test_an_overwrite_comes_back_with_its_bytes_and_mode(self, tmp_path, repo):
        (repo / "a.md").write_text("old\n")
        (repo / "a.md").chmod(0o600)
        actions.apply(plan(tmp_path, write(repo / "a.md", "new\n")))
        assert (repo / "a.md").stat().st_mode & 0o777 == 0o600
        actions.undo()
        assert (repo / "a.md").read_text() == "old\n"
        assert (repo / "a.md").stat().st_mode & 0o777 == 0o600

    def test_a_created_file_is_archived_and_its_new_directories_removed(self, tmp_path, repo):
        run = actions.apply(plan(tmp_path, write(repo / "docs" / "agents" / "x.md", "x")))
        result = actions.undo()
        assert result["archived"] == [str(repo / "docs" / "agents" / "x.md")]
        assert not (repo / "docs").exists()
        assert (store.archive_dir(run) / "undo" / "Code" / "repo" / "docs" / "agents" / "x.md").is_file()
        assert store.runs()[0]["state"] == "undone"

    def test_undo_never_clobbers_an_edit_and_finishes_once_it_is_resolved(self, tmp_path, repo):
        (repo / "a.md").write_text("old")
        run = actions.apply(plan(tmp_path, write(repo / "a.md", "new")))
        (repo / "a.md").write_text("my edit")
        result = actions.undo()
        assert result["blocked"] and (repo / "a.md").read_text() == "my edit"
        assert f"Blocked: {repo / 'a.md'}" in log()[0]
        assert store.find(run)["state"] == "done"
        (repo / "a.md").write_text("new")
        assert actions.undo()["restored"] == [str(repo / "a.md")]
        assert store.find(run)["state"] == "undone"

    def test_undo_twice_does_nothing_the_second_time(self, tmp_path, repo):
        actions.apply(plan(tmp_path, write(repo / "a.md", "x")))
        actions.undo()
        assert actions.undo() == {"run": None, "restored": [], "archived": [], "blocked": []}

    def test_a_move_is_not_reversed_onto_something_else(self, tmp_path, repo):
        (repo / "a").mkdir()
        actions.apply(plan(tmp_path, move(repo / "a", repo / "b")))
        (repo / "b").rename(repo / "elsewhere")
        (repo / "b").mkdir()
        assert "something else" in actions.undo()["blocked"][0]
        assert not (repo / "a").exists()

    def test_an_older_run_is_blocked_by_a_newer_one_on_the_same_file(self, tmp_path, repo):
        first = actions.apply(plan(tmp_path, write(repo / "a.md", "one")))
        actions.apply(plan(tmp_path, write(repo / "a.md", "two")))
        assert actions.undo(first)["blocked"]
        assert (repo / "a.md").read_text() == "two"

    def test_undo_path_reverses_one_file_and_leaves_the_run_open(self, tmp_path, repo):
        run = actions.apply(plan(tmp_path, write(repo / "a.md", "a"), write(repo / "b.md", "b")))
        result = actions.undo(path=str(repo / "b.md"))
        assert result["archived"] == [str(repo / "b.md")]
        assert (repo / "a.md").exists() and store.find(run)["state"] == "done"
        actions.undo()
        assert not (repo / "a.md").exists() and store.find(run)["state"] == "undone"

    def test_undo_all_reverses_every_run_newest_first(self, tmp_path, repo):
        (repo / "a.md").write_text("zero")
        actions.apply(plan(tmp_path, write(repo / "a.md", "one")))
        actions.apply(plan(tmp_path, write(repo / "a.md", "two")))
        results = actions.undo_all()
        assert len(results) == 2 and (repo / "a.md").read_text() == "zero"

    def test_answers_are_recorded_and_undone(self, tmp_path, repo):
        answer = {"type": "answer", "name": "working_mode", "value": "threads", "why": "asked", "repo": str(repo)}
        actions.apply(plan(tmp_path, answer))
        assert store.answer(repo, "working_mode") == "threads"
        actions.undo()
        assert store.answer(repo, "working_mode") is None

    def test_an_unknown_run_is_an_error(self):
        with pytest.raises(actions.ActionError, match="no run named"):
            actions.undo("nope")


def test_the_store_is_a_plain_git_repository(tmp_path, repo):
    actions.apply(plan(tmp_path, write(repo / "a.md", "x")))
    out = subprocess.run(["git", "-C", str(store.home()), "status", "--porcelain"], capture_output=True, text=True)
    assert out.returncode == 0 and out.stdout == ""
    assert (store.home() / ".gitignore").read_text().split() == ["archive/", "baselines/", "lock", "tmp/"]


def test_apply_refuses_a_linked_worktree(tmp_path):
    """A worktree shares its parent's hub, so applying there splits one repo's rules in two."""
    import pytest

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
    import actions

    home = Path(os.environ["HOME"])
    main = home / "main"
    main.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "-C", str(main), "init", "-q"], check=True)
    subprocess.run(
        ["git", "-C", str(main), "-c", "user.email=a@b.c", "-c", "user.name=a",
         "commit", "-q", "--allow-empty", "-m", "init"],
        check=True,
    )
    wt = home / "wt"
    subprocess.run(["git", "-C", str(main), "worktree", "add", "-q", str(wt)], check=True)

    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps({"actions": [{
        "type": "write", "repo": str(wt), "path": str(wt / "AGENTS.md"),
        "content": "# hi\n", "why": "test",
    }]}), encoding="utf-8")

    with pytest.raises(actions.ActionError, match="linked worktree"):
        actions.apply(str(plan))
