"""The author-family provenance store: slots, pull rows, lookup and detection."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import provenance  # noqa: E402


def cfg(tmp_path, **kwargs):
    return provenance.ProvenanceConfig(path=tmp_path / "prov.json", **kwargs)


def test_absent_file_loads_empty(tmp_path):
    store = provenance.FamilyStore(cfg(tmp_path))
    assert store.load() == {}


def test_save_creates_parents_and_mode_and_no_tmp(tmp_path):
    path = tmp_path / "nested" / "dir" / "prov.json"
    store = provenance.FamilyStore(provenance.ProvenanceConfig(path=path))
    store.save({"a": 1})
    assert path.exists()
    assert path.read_text().strip()
    assert (path.stat().st_mode & 0o777) == 0o600
    assert not list(path.parent.glob("*.tmp"))


def test_save_is_atomic_no_tmp_left(tmp_path):
    path = tmp_path / "prov.json"
    store = provenance.FamilyStore(provenance.ProvenanceConfig(path=path))
    store.save({"x": 2})
    assert not (tmp_path / "prov.json.tmp").exists()


def test_non_object_json_raises_valueerror(tmp_path):
    path = tmp_path / "prov.json"
    path.write_text("[1,2,3]", encoding="utf-8")
    store = provenance.FamilyStore(provenance.ProvenanceConfig(path=path))
    with pytest.raises(ValueError):
        store.load()


def test_slot_key_and_row_key_normalise():
    store = provenance.FamilyStore(provenance.ProvenanceConfig(path=Path("/tmp/x.json")))
    assert store.slot_key("repo", "ABC") == "repo@abc"
    assert store.row_key("repo", "7") == "repo#7"
    assert store.row_key("repo", 7) == "repo#7"


def test_record_family_unknown_refused_lists_set(tmp_path):
    store = provenance.FamilyStore(cfg(tmp_path))
    with pytest.raises(ValueError) as exc:
        store.record_family("r", "sha1", "bogus", "src")
    msg = str(exc.value)
    for fam in provenance.DEFAULT_FAMILIES:
        assert fam in msg


def test_record_family_conflicting_refused(tmp_path):
    store = provenance.FamilyStore(cfg(tmp_path))
    store.record_family("r", "sha1", "claude", "src")
    with pytest.raises(ValueError):
        store.record_family("r", "sha1", "codex", "src")


def test_record_family_idempotent_rerecord(tmp_path):
    store = provenance.FamilyStore(cfg(tmp_path, thread="t1"))
    store.record_family("r", "sha1", "claude", "src1", branch="b1")
    store.record_family("r", "sha1", "claude", "src2", branch="b2")
    slot = store.slot("r", "sha1")
    assert slot["family"] == "claude"
    assert slot["source"] == "src2"
    assert slot["branch"] == "b2"


def test_attach_pull_creates_then_joins_families(tmp_path):
    store = provenance.FamilyStore(cfg(tmp_path))
    r1 = store.attach_pull("repo", 1, "owner", "head", {"s1": "claude"})
    assert "claude" in r1["families"]
    store.attach_pull("repo", 1, "owner", "head", {"s2": "codex"})
    row = store.load()["repo#1"]
    assert set(row["families"]) == {"claude", "codex"}
    assert set(row["commits"].values()) == {"claude", "codex"}


def test_attach_pull_cross_owner_refused(tmp_path):
    store = provenance.FamilyStore(cfg(tmp_path))
    store.attach_pull("repo", 1, "ownerA", "head", {"s1": "claude"})
    with pytest.raises(ValueError):
        store.attach_pull("repo", 1, "ownerB", "head", {"s2": "codex"})


def test_attach_pull_ownerless_taken_over_retagged(tmp_path):
    store = provenance.FamilyStore(cfg(tmp_path))
    store.attach_pull("repo", 1, "", "head", {"s1": "claude"})
    result = store.attach_pull("repo", 1, "owner", "head", {"s2": "codex"})
    assert result["retagged"] is True


def test_attach_pull_families_explicit_arg(tmp_path):
    store = provenance.FamilyStore(cfg(tmp_path))
    result = store.attach_pull("repo", 1, "owner", "head", {"s1": "claude"}, families="grok")
    assert "grok" in result["families"]
    assert "claude" in result["families"]


def test_lookup_missing_raises_exact_text(tmp_path):
    store = provenance.FamilyStore(cfg(tmp_path))
    with pytest.raises(provenance.ProvenanceError) as exc:
        store.lookup("repo", 1)
    assert str(exc.value) == "no author family for repo#1"


def test_lookup_wrong_head_refused(tmp_path):
    store = provenance.FamilyStore(cfg(tmp_path))
    store.attach_pull("repo", 1, "owner", "headX", {"s1": "claude"})
    with pytest.raises(provenance.ProvenanceError) as exc:
        store.lookup("repo", 1, "headY")
    assert str(exc.value) == "row is for head headX, not headY"


def test_lookup_returns_row(tmp_path):
    store = provenance.FamilyStore(cfg(tmp_path))
    store.attach_pull("repo", 1, "owner", "headX", {"s1": "claude"})
    row = store.lookup("repo", 1, "headX")
    assert row["head"] == "headX"


def test_detect_adapter_wins(tmp_path):
    store = provenance.FamilyStore(cfg(tmp_path))
    def adapter(repo, env):
        return "codex"
    assert store.detect("repo", {}, adapters=(adapter,)) == "codex"


def test_detect_env_adapter_works(tmp_path):
    store = provenance.FamilyStore(cfg(tmp_path))
    assert store.detect("repo", {"DIGIDEV_AUTHOR_FAMILY": "grok"}) == "grok"


def test_detect_invalid_env_ignored(tmp_path):
    store = provenance.FamilyStore(cfg(tmp_path))
    assert store.detect("repo", {"DIGIDEV_AUTHOR_FAMILY": "bogus"}) is None


def test_detect_none_otherwise(tmp_path):
    store = provenance.FamilyStore(cfg(tmp_path))
    assert store.detect("repo", {}) is None


def test_provenance_error_constant():
    assert provenance.PROVENANCE_ERROR == "no author family for {name}#{number}"


def test_default_families():
    assert provenance.DEFAULT_FAMILIES == frozenset(
        {"antigravity", "claude", "codex", "cursor", "grok", "opencode"}
    )


def test_forbidden_strings_not_in_source():
    source = (ROOT / "lib" / "provenance.py").read_text(encoding="utf-8")
    banned = [
        "/Users",
        "digithings",
        "127.0.0.1",
        "reviewer-bot",
        "sctl",
        "L6",
        "lane",
        "deepseek",
        "qwen",
        "gpt-4",
        "digidev-workspace",
    ]
    for bad in banned:
        assert bad not in source


def test_config_frozen_dataclass():
    import dataclasses
    assert dataclasses.is_dataclass(provenance.ProvenanceConfig)
    c = provenance.ProvenanceConfig(path=Path("/tmp/x.json"))
    with pytest.raises(dataclasses.FrozenInstanceError):
        c.path = Path("/tmp/y.json")


def test_record_family_normalises_case_and_whitespace(tmp_path):
    store = provenance.FamilyStore(cfg(tmp_path))
    row = store.record_family("acme/widgets", "AbC123", " Claude ", source="t")
    assert row["family"] == "claude"
    assert store.slot("acme/widgets", "abc123")["family"] == "claude"


def test_detect_normalises_values_and_ignores_unknown_adapters(tmp_path):
    store = provenance.FamilyStore(cfg(tmp_path))
    assert store.detect(tmp_path, env={}, adapters=(lambda repo, env: "mystery",)) is None
    assert store.detect(tmp_path, env={}, adapters=(lambda repo, env: " Codex ",)) == "codex"
    assert store.detect(tmp_path, env={"DIGIDEV_AUTHOR_FAMILY": " OPENCODE "}) == "opencode"


def test_lookup_error_text_matches_the_row_key_for_non_int_numbers(tmp_path):
    store = provenance.FamilyStore(cfg(tmp_path))
    with pytest.raises(provenance.ProvenanceError) as info:
        store.lookup("acme/widgets", "seven")
    assert str(info.value) == "no author family for acme/widgets#seven"
    with pytest.raises(provenance.ProvenanceError) as info:
        store.lookup("acme/widgets", 7)
    assert str(info.value) == "no author family for acme/widgets#7"
