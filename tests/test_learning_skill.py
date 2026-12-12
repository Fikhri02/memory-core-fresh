"""The learning skill's files must agree with each other, with the spec and with the agent. Stdlib only (the spec check needs PyYAML)."""

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "plugins/violet-skills/skills/learning"
AGENT = ROOT / "plugins/violet-skills/agents/learning-style.md"


try:
    import yaml  # noqa: F401
    sys.path.insert(0, str(ROOT / "adapters"))
    import spec_loader
except ImportError:
    spec_loader = None

MODES = ["start", "continue", "learn", "revise", "log-chatgpt", "save"]


def spec_entry(name: str) -> dict:
    """The framework repo ships the template; an installed memory has its own rendered spec."""
    path = next(p for p in (ROOT / "memory-core.yaml", ROOT / "memory-core-template.yaml") if p.is_file())
    return spec_loader.load_spec(path).skills[name].raw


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


class Wiring(unittest.TestCase):
    def test_router_names_every_mode_and_nothing_else(self):
        named = re.findall(r"(?m)^\| `([a-z-]+)` \|.*`modes/([a-z-]+)\.md` \|$", read(SKILL / "SKILL.md"))
        self.assertEqual([(m, m) for m in MODES], named)
        self.assertEqual(sorted(MODES), sorted(p.stem for p in (SKILL / "modes").glob("*.md")))

    def test_level_two_everywhere(self):
        self.assertIn("\n- **Lv.2** —", read(SKILL / "SKILL.md"))

    @unittest.skipUnless(spec_loader, "PyYAML is not installed")
    def test_spec_matches_the_skill(self):
        entry = spec_entry("learning")
        self.assertEqual(MODES, list(entry["commands"]))
        self.assertEqual(2, entry["level"])
        self.assertIn(2, entry["level_history"])
        explicit = entry["triggers"]["explicit"]
        for command in entry["commands"].values():
            for trigger in command["triggers"]:
                self.assertIn(trigger, explicit)

    def test_description_says_what_is_not_learning(self):
        front = read(SKILL / "SKILL.md").split("---")[1]
        for phrase in ("log chatgpt", "quick-fire", "revise this doc", "I want to learn why this fails", "Bare 'save'"):
            self.assertIn(phrase, front)

    def test_commands_in_the_modes_exist(self):
        sys.path.insert(0, str(ROOT / "mcp-spike"))
        import learning
        usage = learning.__doc__
        text = "\n".join(read(p) for p in SKILL.rglob("*.md"))
        for group, verb in set(re.findall(r"learning\.py (anchor|chatgpt) ([a-z]+)", text)):
            self.assertIn(f"learning.py {group} {verb}", usage)
        for flag in set(re.findall(r"(?:learning|quiz_check)\.py[^`\n]*?(--[a-z]+)", text)):
            source = read(ROOT / "mcp-spike/learning.py") + read(ROOT / "mcp-spike/quiz_check.py")
            self.assertIn(f'"{flag}"', source, flag)

    def test_values_are_single_quoted_on_the_command_line(self):
        """A chat title or example can hold backticks and $, which the shell runs inside double quotes."""
        for path in (SKILL / "modes").glob("*.md"):
            for span in re.findall(r"`([^`]*(?:learning\.py|anchor (?:add|seen|alias|freeze|get)|chatgpt (?:mark|listed))[^`]*)`", read(path)):
                self.assertNotIn('"', span, path.name)
        self.assertIn("single quotes", read(SKILL / "modes/log-chatgpt.md"))
        self.assertIn("single quotes", read(SKILL / "modes/save.md"))

    @unittest.skipUnless(spec_loader, "PyYAML is not installed")
    def test_every_tool_is_told_that_editing_is_not_revising(self):
        """The other adapters print no skill description, only three rules and the start of each first step."""
        import codex_adapter
        import generic_adapter
        path = next(p for p in (ROOT / "memory-core.yaml", ROOT / "memory-core-template.yaml") if p.is_file())
        spec = spec_loader.load_spec(path)
        codex = codex_adapter._skill_section("learning", spec.skills["learning"])
        generic = generic_adapter._full_skills_block(spec)
        for text in (codex, generic[generic.index("### Learning"):].split("\n### ", 1)[0]):
            for said in ("revise this doc", "I want to learn why", "The first anchor wins", "never by hand"):
                self.assertIn(said, text)
        for name in ("learn", "revise"):
            first = spec.skills["learning"].raw["commands"][name]["protocol"][0]["description"]
            self.assertIn("Only as a command", first[:50])

    def test_old_rules_are_gone(self):
        texts = {p.name: read(p) for p in [*SKILL.rglob("*.md"), ROOT / "learning/README.md"]}
        texts["save-project-management"] = read(ROOT / "plugins/violet-skills/skills/save-project-management/modes/save.md")
        for spec in ("memory-core.yaml", "memory-core-template.yaml"):
            if (ROOT / spec).is_file():
                block = re.search(r"(?ms)^  learning:\n.*?(?=^  [a-z-]+:\n)", read(ROOT / spec))[0]
                texts[spec] = block
                texts[f"{spec} 5a"] = read(ROOT / spec).split('step: "5a"', 1)[1][:900]
        for name, text in texts.items():
            for gone in ("Exercises/", "confirmed quiz", "enters at", "enter at `shaky`", "at shaky", "moves to shaky", "set it to `shaky`"):
                self.assertNotIn(gone, text, name)


class QuestionsCarryConcepts(unittest.TestCase):
    SKILLS = ROOT / "plugins/violet-skills/skills"

    def mode(self, skill: str, name: str) -> str:
        text = read(self.SKILLS / skill / "SKILL.md")
        return re.search(rf"(?ms)^### {name}\n.*?(?=^##)", text)[0]

    def test_quiz_stamps_new_questions_only(self):
        text = read(self.SKILLS / "quiz/SKILL.md")
        self.assertIn('`"concept": "{id}"`', text)
        self.assertIn("A review never gains", self.mode("quiz", "daily"))
        for name in ("topic", "daily"):
            self.assertIn("**Concept ids**", self.mode("quiz", name), name)
            self.assertIn("warning", self.mode("quiz", name), name)

    def test_daily_order_is_named_then_weak_then_recent(self):
        step = self.mode("quiz", "daily").split("**Step 2**")[0]
        places = [step.index(part) for part in ("what the user names", "weak concepts", "recently")]
        self.assertEqual(sorted(places), places)

    def test_save_hand_off_is_a_short_quiz(self):
        self.assertIn("3 to 5", self.mode("quiz", "topic"))
        self.assertIn("3 to 5", read(SKILL / "modes/save.md"))

    def test_practice_rubric_carries_the_concept(self):
        self.assertIn("`concept`", self.mode("practice", "today"))

    def test_levels(self):
        for name, level in (("quiz", 3), ("practice", 2)):
            text = read(self.SKILLS / name / "SKILL.md")
            self.assertEqual(level, max(int(n) for n in re.findall(r"(?m)^- \*\*Lv\.(\d)\*\*", text)), name)
            if spec_loader:
                entry = spec_entry(name)
                self.assertEqual(level, entry["level"], name)
                self.assertIn(level, entry["level_history"], name)
                self.assertIn("concept", str(entry["protocol"]), name)


if __name__ == "__main__":
    unittest.main()
