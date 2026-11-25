"""Tests for generate_notice.py: pure rendering and splicing (no uv needed)."""

from __future__ import annotations

import unittest

import generate_notice as gn
import licence_gate as lg


def _row(name: str, version: str, kind: str | None = None) -> dict:
    entry = None
    if kind is not None:
        entry = {
            "kind": kind,
            "artifact_sha256": "a" * 64,
            "text_sha256": None if kind == "verified-absence" else "b" * 64,
        }
    return {"name": name, "version": version, "notice_entry": entry}


CLOSURE = [
    _row("Zeta_pkg", "1.0", "attribution-license"),
    _row("alpha-pkg", "2.0"),
    _row("beta", "0.1", "notice-file"),
    _row("Alpha_Pkg", "1.0", "verified-absence"),
    _row("gamma", "3.1"),
]


class RenderBlockTests(unittest.TestCase):
    def test_deterministic_and_order_independent(self) -> None:
        block = gn.render_block(CLOSURE)
        self.assertEqual(block, gn.render_block(CLOSURE))
        self.assertEqual(block, gn.render_block(list(reversed(CLOSURE))))

    def test_block_is_bounded_by_markers_and_newline_terminated(self) -> None:
        lines = gn.render_block(CLOSURE).splitlines()
        self.assertEqual(lines[0], gn.BEGIN)
        self.assertEqual(lines[-1], gn.END)
        self.assertTrue(gn.render_block(CLOSURE).endswith("\n"))

    def test_each_evidence_line_is_present_verbatim(self) -> None:
        lines = gn.render_block(CLOSURE).splitlines()
        for row in CLOSURE:
            line = lg.notice_evidence_line(row)
            if line is not None:
                self.assertIn(line, lines)

    def test_unevidenced_rows_listed_without_evidence_lines(self) -> None:
        block = gn.render_block(CLOSURE)
        self.assertIn("alpha-pkg 2.0", block.splitlines())
        self.assertIn("gamma 3.1", block.splitlines())
        self.assertNotIn("alpha-pkg 2.0 |", block)

    def test_header_counts(self) -> None:
        block = gn.render_block(CLOSURE)
        self.assertIn("Rows: 5. With NOTICE evidence: 3. Without: 2.", block)

    def test_empty_closure_renders_markers_and_zero_counts(self) -> None:
        block = gn.render_block([])
        self.assertIn("Rows: 0. With NOTICE evidence: 0. Without: 0.", block)
        self.assertEqual(block.splitlines()[0], gn.BEGIN)
        self.assertEqual(block.splitlines()[-1], gn.END)

    def test_non_dict_rows_are_ignored(self) -> None:
        self.assertEqual(gn.render_block([None, "x", *CLOSURE]), gn.render_block(CLOSURE))

    def test_closure_change_is_drift(self) -> None:
        changed = [dict(CLOSURE[0], version="1.1")] + CLOSURE[1:]
        self.assertNotEqual(gn.render_block(changed), gn.render_block(CLOSURE))


class SpliceTests(unittest.TestCase):
    BASE = "NOTICE — base image\nline two\n"

    def test_appends_when_no_markers_and_keeps_base_bytes(self) -> None:
        block = gn.render_block(CLOSURE)
        out = gn.splice(self.BASE, block)
        self.assertTrue(out.startswith(self.BASE))
        self.assertTrue(out.endswith(block))

    def test_replaces_only_the_marker_span(self) -> None:
        existing = "HEAD\n" + gn.BEGIN + "\nstale\n" + gn.END + "\nTAIL\n"
        block = gn.render_block(CLOSURE)
        self.assertEqual(gn.splice(existing, block), "HEAD\n" + block + "TAIL\n")

    def test_base_above_begin_is_preserved_after_regeneration(self) -> None:
        block = gn.render_block(CLOSURE)
        first = gn.splice(self.BASE, block)
        second = gn.splice(first, gn.render_block(CLOSURE[:2]))
        self.assertEqual(second.split(gn.BEGIN)[0], first.split(gn.BEGIN)[0])
        self.assertTrue(second.startswith(self.BASE))

    def test_idempotent(self) -> None:
        block = gn.render_block(CLOSURE)
        once = gn.splice(self.BASE, block)
        self.assertEqual(gn.splice(once, block), once)

    def test_check_is_clean_after_write(self) -> None:
        block = gn.render_block(CLOSURE)
        desired = gn.splice(self.BASE, block)
        self.assertEqual(gn.splice(desired, block), desired)

    def test_drift_is_detected_when_closure_changes(self) -> None:
        block = gn.render_block(CLOSURE)
        desired = gn.splice(self.BASE, block)
        changed = gn.render_block(CLOSURE[1:])
        self.assertNotEqual(gn.splice(desired, changed), desired)

    def test_begin_without_end_is_malformed(self) -> None:
        with self.assertRaises(gn.NoticeError) as ctx:
            gn.splice(gn.BEGIN + "\nno end\n", gn.render_block(CLOSURE))
        self.assertEqual(ctx.exception.reason, "markers-malformed")

    def test_duplicate_begin_is_malformed(self) -> None:
        text = gn.BEGIN + "\n" + gn.END + "\n" + gn.BEGIN + "\n" + gn.END + "\n"
        with self.assertRaises(gn.NoticeError) as ctx:
            gn.splice(text, gn.render_block(CLOSURE))
        self.assertEqual(ctx.exception.reason, "markers-malformed")

    def test_end_before_begin_is_malformed(self) -> None:
        text = gn.END + "\n" + gn.BEGIN + "\n"
        with self.assertRaises(gn.NoticeError) as ctx:
            gn.splice(text, gn.render_block(CLOSURE))
        self.assertEqual(ctx.exception.reason, "markers-malformed")


if __name__ == "__main__":
    unittest.main()
