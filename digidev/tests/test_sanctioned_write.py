"""The sanctioned-write primitive: the predicate, and the writer that obeys it.

One promise in two halves. The predicate says yes only for a path that is
inside the injected root *and* under an injected prefix, and it says no when
the prefix list is empty - a configuration mistake sanctions nothing rather
than everything. The writer asks the predicate before it touches disk, so a
refusal leaves the existing bytes exactly as they were.

Port of the private primitive; every fact it needs is injected.
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import sanctioned_write  # noqa: E402


@pytest.fixture()
def tree(tmp_path):
    root = tmp_path / "overlay"
    (root / "lanes").mkdir(parents=True)
    (root / "tools").mkdir()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    return root, elsewhere


def policy(root, *prefixes):
    return sanctioned_write.WritePolicy(root=root, prefixes=tuple(Path(p) for p in prefixes))


def test_inside_root_and_matching_prefix_is_allowed(tree):
    root, _ = tree
    target = root / "lanes" / "brief.md"
    verdict = sanctioned_write.check(target, policy(root, "lanes"))
    assert verdict["allowed"] is True
    assert verdict["path"] == str(target.resolve())
    assert verdict["reason"]


def test_inside_root_without_a_matching_prefix_is_refused(tree):
    root, _ = tree
    verdict = sanctioned_write.check(root / "tools" / "gate.py", policy(root, "lanes"))
    assert verdict["allowed"] is False
    assert verdict["path"] == str((root / "tools" / "gate.py").resolve())
    assert verdict["reason"]


def test_outside_the_root_is_refused_even_with_a_matching_relative_name(tree):
    root, elsewhere = tree
    verdict = sanctioned_write.check(elsewhere / "lanes" / "brief.md", policy(root, "lanes"))
    assert verdict["allowed"] is False
    assert verdict["reason"]


def test_a_symlink_out_of_the_root_is_refused(tree):
    root, elsewhere = tree
    (root / "lanes" / "escape").symlink_to(elsewhere)
    verdict = sanctioned_write.check(root / "lanes" / "escape" / "secret.md", policy(root, "lanes"))
    assert verdict["allowed"] is False


def test_a_dotdot_escape_is_refused(tree):
    root, _ = tree
    escape = root / "lanes" / ".." / ".." / "elsewhere" / "secret.md"
    assert sanctioned_write.check(escape, policy(root, "lanes"))["allowed"] is False


def test_an_empty_prefix_list_sanctions_nothing(tree):
    root, _ = tree
    target = root / "lanes" / "brief.md"
    assert sanctioned_write.check(target, policy(root))["allowed"] is False
    built = sanctioned_write.policy_from_config(root, {"sanctioned_writes": []})
    assert sanctioned_write.check(target, built)["allowed"] is False
    assert sanctioned_write.check(target, sanctioned_write.policy_from_config(root, {}))["allowed"] is False


def test_absolute_and_parent_prefixes_are_discarded(tree):
    root, _ = tree
    built = sanctioned_write.policy_from_config(
        root, {"sanctioned_writes": ["/tmp/lanes", "../elsewhere", "lanes"]}
    )
    assert built.prefixes == (Path("lanes"),)


def test_the_writer_writes_an_allowed_path(tree):
    root, _ = tree
    target = root / "lanes" / "brief.md"
    writer = sanctioned_write.Writer(policy(root, "lanes"))
    result = writer(target, "hello\n")
    assert result == {"written": True, "path": str(target.resolve()), "reason": "written"}
    assert target.read_text() == "hello\n"
    assert not list(target.parent.glob("*.tmp"))


def test_a_refused_write_leaves_the_file_byte_identical(tree):
    root, _ = tree
    target = root / "lanes" / "brief.md"
    target.write_bytes(b"keep me byte for byte\n")
    called = []

    def atomic(path, data, mode=None):  # pragma: no cover - must not run
        called.append(path)

    writer = sanctioned_write.Writer(policy(root, "tools"), atomic=atomic)
    result = writer(target, "overwritten\n")
    assert result["written"] is False
    assert result["path"] == str(target.resolve())
    assert result["reason"]
    assert called == []
    assert target.read_bytes() == b"keep me byte for byte\n"
    assert sorted(p.name for p in target.parent.iterdir()) == ["brief.md"]


def test_a_refused_write_never_creates_the_parent(tree):
    root, _ = tree
    target = root / "tools" / "nested" / "new.md"
    writer = sanctioned_write.Writer(policy(root, "lanes"))
    assert writer(target, "no\n")["written"] is False
    assert not target.parent.exists()


def test_inputs_resolve_relative_to_the_root(tree):
    root, _ = tree
    verdict = sanctioned_write.check("lanes/brief.md", policy(root, "lanes"))
    assert verdict["allowed"] is True
    assert verdict["path"] == str((root / "lanes" / "brief.md").resolve())


def test_the_module_carries_no_house_paths_or_org_constants():
    source = (ROOT / "lib" / "sanctioned_write.py").read_text(encoding="utf-8")
    assert "/Users/" not in source
    assert "~/" not in source
    assert "digithings" not in source.lower()

def test_a_prefix_equal_to_the_root_sanctions_the_whole_root(tree):
    root, _ = tree
    built = sanctioned_write.WritePolicy(root=root, prefixes=(Path("."),))
    assert sanctioned_write.check(root / "tools" / "gate.py", built)["allowed"] is True


def test_a_prefix_that_is_a_file_sanctions_nothing(tree):
    root, _ = tree
    (root / "lanes" / "file.md").write_text("x", encoding="utf-8")
    built = sanctioned_write.WritePolicy(root=root, prefixes=(Path("lanes/file.md"),))
    assert sanctioned_write.check(root / "lanes" / "file.md" / "child.md", built)["allowed"] is False


def test_the_root_itself_is_allowed_only_under_matching_prefix_semantics(tree):
    root, _ = tree
    assert sanctioned_write.check(root, policy(root, "lanes"))["allowed"] is False
    assert sanctioned_write.check(root, sanctioned_write.WritePolicy(root=root, prefixes=(Path("."),)))["allowed"] is True


def test_a_missing_root_is_refused(tmp_path):
    missing = tmp_path / "absent"
    assert sanctioned_write.check(missing / "lanes" / "x.md", policy(missing, "lanes"))["allowed"] is False
