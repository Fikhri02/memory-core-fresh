"""Tests for mcp-spike/pm_context.py — the one-call project context for save project. Stdlib only."""

import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mcp-spike"))

import pm_context as pc  # noqa: E402


def write(root: Path, rel: str, text: str) -> Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


OLDEST_FIRST = "# Timeline\n\n## 2026-11-27\n- a\n\n## 2026-11-28\n- b\n\n## 2026-11-29\n- c\n"
NEWEST_FIRST = "# Timeline\n\n## 2026-11-29\n- c\n\n## 2026-11-28\n- b\n\n## 2026-11-27\n- a\n"


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        write(self.root, "project-management/_template/timeline.md", "x")
        write(self.root, "project-management/game-one/Timeline.md", OLDEST_FIRST)
        write(self.root, "project-management/game-one/General.md", "# General\n\nThe tower leans by balance.\n")
        write(self.root, "project-management/game-one/Features/Tower/Overview.md", "# Tower\n\n- tower tilt rule\n")
        write(self.root, "project-management/shop-app/Timeline.md", NEWEST_FIRST)

    def run_cli(self, *args) -> tuple[int, str]:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = pc.main(["--root", str(self.root), "--today", "2026-11-30", *args])
        return code, buf.getvalue()


class Timeline(Base):
    def test_oldest_first_appends_and_shows_last_two(self):
        f = pc.timeline_facts(OLDEST_FIRST, "2026-11-30")
        self.assertTrue(f["order"].startswith("oldest-first"))
        self.assertFalse(f["today"])
        self.assertEqual(["2026-11-28", "2026-11-29"], [d for d, _ in f["recent"]])

    def test_newest_first_inserts_at_top_and_shows_first_two(self):
        f = pc.timeline_facts(NEWEST_FIRST, "2026-11-29")
        self.assertTrue(f["order"].startswith("newest-first"))
        self.assertTrue(f["today"])
        self.assertEqual(["2026-11-29", "2026-11-28"], [d for d, _ in f["recent"]])

    def test_single_entry_is_unknown_order(self):
        self.assertTrue(pc.timeline_facts("## 2026-11-29\n- c\n", "x")["order"].startswith("unknown"))


class Cli(Base):
    def test_full_context_in_one_print(self):
        code, out = self.run_cli("game-one", "--grep", "tower,tilt")
        self.assertEqual(0, code)
        self.assertIn("order oldest-first", out)
        self.assertIn("today (2026-11-30) has no section yet", out)
        self.assertIn("features with an Overview: Tower", out)
        self.assertIn("## 2026-11-29", out)
        self.assertNotIn("## 2026-11-27", out)
        self.assertIn("project-management/game-one/General.md:3:", out)
        self.assertIn("Features/Tower/Overview.md:3:", out)
        self.assertIn("sync: off", out)

    def test_substring_match_resolves_one_project(self):
        code, out = self.run_cli("GAME")
        self.assertEqual(0, code)
        self.assertIn("project: game-one", out)

    def test_ambiguous_and_unknown(self):
        write(self.root, "project-management/game-two/Timeline.md", OLDEST_FIRST)
        code, out = self.run_cli("game")
        self.assertEqual(2, code)
        self.assertIn("game-one, game-two", out)
        code, out = self.run_cli("nothing")
        self.assertEqual(1, code)
        self.assertNotIn("_template", out)

    def test_missing_timeline_says_stop(self):
        write(self.root, "project-management/bare/General.md", "x")
        code, out = self.run_cli("bare")
        self.assertEqual(0, code)
        self.assertIn("timeline: MISSING", out)

    def test_ecosystem_and_learning_links(self):
        write(self.root, "ecosystem/arcade/map.md", "# Arcade\n\n| game-one | the game |\n")
        write(self.root, "ecosystem/arcade/features/scores.md", "tower scores\n")
        write(self.root, "learning/godot/Projects.md", "- `game-one` — physics\n")
        write(self.root, "learning/_template/Projects.md", "- `game-one`\n")
        code, out = self.run_cli("game-one", "--grep", "tower")
        self.assertIn("ecosystems: arcade (ecosystem/arcade/map.md)", out)
        self.assertIn("learning topics linking it: godot", out)
        self.assertIn("ecosystem/arcade/features/scores.md:1:", out)


if __name__ == "__main__":
    unittest.main()
