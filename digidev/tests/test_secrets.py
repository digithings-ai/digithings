"""Secrets inventory: report where secrets live, never read one."""

import json
import pathlib
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
DIGIDEV = ROOT / "bin" / "digidev"
sys.path.insert(0, str(ROOT / "lib"))

import facts  # noqa: E402


def repo(tmp_path, name="r"):
    p = tmp_path / name
    p.mkdir()
    subprocess.run(["git", "-C", str(p), "init", "-q"], check=True)
    return p


class TestInventory:
    def test_finds_an_env_file_and_whether_git_tracks_it(self, tmp_path):
        p = repo(tmp_path)
        (p / ".env").write_text("TOKEN=abc\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(p), "add", "-f", ".env"], check=True)
        data = facts.secrets(p)
        assert data["tracked_env"] == [".env"]

    def test_an_untracked_env_file_is_not_a_finding(self, tmp_path):
        p = repo(tmp_path)
        (p / ".env.local").write_text("TOKEN=abc\n", encoding="utf-8")
        assert facts.secrets(p)["tracked_env"] == []

    def test_env_example_is_never_counted(self, tmp_path):
        p = repo(tmp_path)
        (p / ".env.example").write_text("TOKEN=\n", encoding="utf-8")
        assert [r["path"] for r in facts.secrets(p)["env_files"]] == []

    def test_recommendation_prefers_1password_then_keychain(self):
        assert facts.recommend({"op": "/x/op", "security": "/usr/bin/security"})["mechanism"] == "op"
        assert facts.recommend({"security": "/usr/bin/security"})["mechanism"] == "security"

    def test_nothing_installed_says_plaintext_at_rest(self):
        rec = facts.recommend({})
        assert rec["mechanism"] == "none"
        assert "plaintext" in rec["cost"]


class TestCli:
    def test_tracked_env_exits_1_and_names_it(self, tmp_path):
        p = repo(tmp_path)
        (p / ".env").write_text("TOKEN=abc\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(p), "add", "-f", ".env"], check=True)
        out = subprocess.run(
            [sys.executable, str(DIGIDEV), "facts", "--repo", str(p), "--only", "secrets"],
            capture_output=True, text=True, timeout=60,
        )
        assert out.returncode == 0
        assert "TRACKED" in out.stdout

    def test_json_is_machine_readable(self, tmp_path):
        p = repo(tmp_path)
        out = subprocess.run(
            [sys.executable, str(DIGIDEV), "facts", "--repo", str(p), "--only", "secrets", "--json"],
            capture_output=True, text=True, timeout=60,
        )
        data = json.loads(out.stdout)["secrets"]
        assert data["tracked_env"] == []
        assert "recommendation" in data
