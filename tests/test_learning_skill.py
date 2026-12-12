"""The learning skill's files must agree with each other, with the spec and with the agent. Stdlib only (the spec check needs PyYAML)."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "plugins/violet-skills/skills/learning"
AGENT = ROOT / "plugins/violet-skills/agents/learning-style.md"


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


class Teaching(unittest.TestCase):
    def test_agent_only_reads(self):
        front = read(AGENT).split("---")[1]
        self.assertRegex(front, r"(?m)^name: learning-style$")
        self.assertRegex(front, r"(?m)^tools: Read$")
        self.assertRegex(front, r"(?m)^model: sonnet$")

    def test_style_guide_has_both_shapes(self):
        text = read(SKILL / "style.md")
        for heading in ("## Deep dive", "## Quick-fire", "## Always"):
            self.assertIn(f"\n{heading}\n", text)

    def test_teaching_modes_have_the_standard_parts(self):
        for mode in ("learn", "revise"):
            for part in ("## Context Guard", "## Protocol", "## Rules"):
                with self.subTest(mode=mode, part=part):
                    self.assertIn(f"\n{part}\n", read(SKILL / f"modes/{mode}.md"))

    def test_every_lookup_result_is_handled_the_same_in_both_modes(self):
        tables = [re.search(r"(?ms)^\| `source` .*?(?=\n\n)", read(SKILL / f"modes/{mode}.md"))[0] for mode in ("learn", "revise")]
        self.assertEqual(tables[0], tables[1])
        for source in ("anchors", "knowledge", "near", "section", "none"):
            self.assertIn(f"`{source}`", tables[0])

    def test_no_mermaid(self):
        for path in [AGENT, *SKILL.rglob("*.md")]:
            self.assertNotIn("```mermaid", read(path), path.name)


if __name__ == "__main__":
    unittest.main()
