"""Tests for ram.py show and save — the one-call RAM read and write the save-memory skill uses. Stdlib only."""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mcp-spike"))

import ram  # noqa: E402

NOW = datetime(2026, 11, 30, 10, 0)


def write(root: Path, rel: str, text: str) -> Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def block(date: str, title: str) -> str:
    return f"### {date} — {title}\n\n- {title}\n\n"


RAM = ("# Session RAM — laptop-a\n**Device**: laptop-a · `id-a` · **Last activity**: 2026-11-29 09:00\n"
       "**Last session**: old\n\n"
       "## Session RAM Status\n**Focus**: old focus\n**Repos**:\n- `~/a` · main\n**Open loops**:\n- old loop\n\n"
       "## Session Recap (For AI Restart)\n*Quick summary when the AI loads after a close/reopen*\n\n"
       + block("2026-11-29", "c") + block("2026-11-28", "b") + block("2026-11-27", "a"))


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        write(self.root, "device/id.md", "id: id-a\nname: laptop-a\n")
        self.path = write(self.root, "main/ram/laptop-a.md", RAM)

    def text(self) -> str:
        return self.path.read_text(encoding="utf-8")


class Show(Base):
    def test_prints_header_status_and_only_the_newest_block(self):
        out = ram.show(self.root)
        self.assertIn("path: main/ram/laptop-a.md", out)
        self.assertIn("**Focus**: old focus", out)
        self.assertIn("session blocks: 3", out)
        self.assertIn("### 2026-11-29 — c", out.split("--- newest block ---")[1])
        self.assertNotIn("- b", out.split("--- newest block ---")[1])

    def test_creates_ram_when_missing(self):
        self.path.unlink()
        out = ram.show(self.root)
        self.assertTrue(self.path.is_file())
        self.assertIn("session blocks: 0", out)


class Save(Base):
    def test_rewrites_status_adds_block_on_top_and_trims_to_three(self):
        res = ram.save(self.root, "today's work", "next: ship it", ["~/b · feat/x"], ["review PR"],
                       block("2026-11-30", "d"), NOW)
        t = self.text()
        self.assertIn("**Focus**: next: ship it", t)
        self.assertIn("- `~/b` · feat/x", t)
        self.assertNotIn("old focus", t)
        self.assertNotIn("old loop", t)
        self.assertLess(t.index("### 2026-11-30 — d"), t.index("### 2026-11-29 — c"))
        self.assertNotIn("### 2026-11-27", t)
        self.assertEqual(1, len(res["archived"]))
        self.assertTrue(res["check"]["ok"], res["check"])
        self.assertIn("**Last session**: today's work", t)
        self.assertIn("2026-11-27", (self.root / "main/session-archive.md").read_text(encoding="utf-8"))

    def test_same_heading_replaces_instead_of_duplicating(self):
        ram.save(self.root, "s", "f", [], [], "### 2026-11-29 — c\n\n- c, updated\n", NOW)
        t = self.text()
        self.assertEqual(1, t.count("### 2026-11-29 — c"))
        self.assertIn("- c, updated", t)
        self.assertIn("### 2026-11-27 — a", t)

    def test_without_block_only_status_and_header_change(self):
        ram.save(self.root, "s", "f", [], [], None, NOW)
        t = self.text()
        self.assertEqual(3, len(ram.session_parts(t)[1]))
        self.assertIn("**Focus**: f\n**Repos**:\n**Open loops**:\n", t)

    def test_first_block_goes_under_the_recap_heading(self):
        self.path.unlink()
        ram.save(self.root, "s", "f", [], [], block("2026-11-30", "first"), NOW)
        t = self.text()
        self.assertLess(t.index("## Session Recap"), t.index("### 2026-11-30 — first"))
        self.assertTrue(ram.check(self.root)["ok"])

    def test_bad_input_changes_nothing(self):
        for args in (("two\nlines", [], []), ("f", ["~/a"], []), ("f", [], [str(i) for i in range(6)])):
            with self.assertRaises(ram.SaveError):
                ram.save(self.root, "s", args[0], args[1], args[2], None, NOW)
        with self.assertRaises(ram.SaveError):
            ram.save(self.root, "s", "f", [], [], "no heading here", NOW)
        self.assertEqual(RAM, self.text())

    def test_cli_reads_block_from_stdin_and_prints_json(self):
        stdin, sys.stdin = sys.stdin, io.StringIO(block("2026-11-30", "cli"))
        self.addCleanup(setattr, sys, "stdin", stdin)
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = ram.main(["--root", str(self.root), "save", "--summary", "s", "--focus", "f",
                             "--repo", "~/c · main", "--loop", "x", "--block-file", "-"])
        self.assertEqual(0, code)
        self.assertEqual("main/ram/laptop-a.md", json.loads(buf.getvalue())["path"])
        self.assertIn("### 2026-11-30 — cli", self.text())

    def test_cli_error_exits_2_with_json(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = ram.main(["--root", str(self.root), "save", "--summary", "s", "--focus", "f", "--repo", "nobranch"])
        self.assertEqual(2, code)
        self.assertIn("error", json.loads(buf.getvalue()))


if __name__ == "__main__":
    unittest.main()
