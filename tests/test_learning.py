"""Tests for mcp-spike/learning.py — the topic brief, quiz-driven ratings and the ChatGPT log. Stdlib only."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "mcp-spike"))

import health  # noqa: E402
import learning as ln  # noqa: E402
import learning_anchors as la  # noqa: E402

TODAY = date(2027, 1, 6)
HEAD = "| Concept | Module | Confidence | Last reviewed | Note |\n|---------|--------|-----------|---------------|------|\n"

GENERAL = """# Onboarding

**Status**: active
**Source**: course — the plan page
**Started**: 2026-12-21
**Pace**: 8 weeks from 2026-12-21, 10 h/week
"""

PLAN = """# Onboarding — Study plan

<!--
## M9 — Commented out
- [ ] M9.1 Never read this
-->

## M1 — Basics ✓
- [x] M1.1 Explain a log

## M2 — Messaging
- [x] M2.1 Explain partitions
- [ ] M2.2 Explain consumer groups with one example
Concepts: partitions, outbox-pattern

## M3 — Storage
- [ ] M3.1 Explain an index

## On the job

### Days 1–30
- [x] J1 Laptop and access
- [ ] J2 First small change merged

## Off-plan
- 2027-01-02 · here · tracing — came up in a lesson
- 2027-01-05 · ChatGPT · saga — asked in "tell me about brokers"
"""

LOG = """
## Log

### 2027-01-04
- [here] learn — covered: partitions · ticked: M2.1

### 2027-01-05
- [ChatGPT] "tell me about brokers" (12345678) — covered: brokers, topics · off-plan: saga

### 2026-11-05
- [ChatGPT] "an old chat" (aaaaaaaa) — covered: queues
"""


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.n = 0
        self.topic("onboarding", GENERAL, PLAN, self.rows("partitions", "outbox-pattern", "brokers") + LOG)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text if isinstance(text, str) else json.dumps(text), encoding="utf-8")

    def read(self, rel):
        return (self.root / rel).read_text(encoding="utf-8")

    def topic(self, slug, general, plan, progress):
        self.write(f"learning/{slug}/General.md", general)
        self.write(f"learning/{slug}/Study-Plan.md", plan)
        self.write(f"learning/{slug}/Progress.md", "# Progress\n\n" + progress)

    def rows(self, *concepts):
        return HEAD + "".join(f"| {c} | M2 | — | — | — |\n" for c in concepts)

    def answers(self, concept, *marks, day=1):
        """marks: r right, w wrong, s sure but wrong. One attempt each, on following days."""
        self.write(f"quiz/topics/{concept}.json", {"id": concept, "questions": [{"id": f"{concept}-01", "format": "mcq", "concept": concept}]})
        for i, m in enumerate(marks):
            self.n += 1
            self.write(f"quiz/results/r/{self.n}.json", {
                "mode": "full", "startedAt": f"2027-01-{day + i:02d}T04:00:00.000Z",
                "answers": [{"questionId": f"{concept}-01", "format": "mcq", "correct": m == "r", "confidence": "sure" if m == "s" else "fair"}]})

    def brief(self, slug="onboarding", today=TODAY):
        return ln.brief(self.root, slug, today)


class Brief(Fixture):
    def test_course_brief(self):
        self.answers("outbox-pattern", "w", "r", "w", "s")
        self.answers("partitions", "r", "w")
        self.assertEqual([
            "Onboarding · week 3 of 8 · M2 Messaging · 1 of 2 objectives left",
            'Last: 5 Jan, ChatGPT, "tell me about brokers" — brokers, topics',
            "Before: 4 Jan, here, learn — partitions, ticked M2.1",
            "Off-plan so far: 2 (latest saga, 5 Jan, ChatGPT)",
            "Weak (Quiz Player): outbox-pattern 1/4, 1 sure-but-wrong · partitions 1/2",
            "Next up: M2.2 Explain consumer groups with one example",
        ], self.brief())

    def test_open_topic_brief(self):
        self.topic("backend", "# Backend\n\n**Status**: active\n**Source**: open\n",
                   "# Backend\n\n## Covered\n- 2027-01-01 · here · tracing\n- 2027-01-02 · here · caching — asked\n- 2027-01-01 · ChatGPT · outbox-pattern\n",
                   self.rows("tracing", "caching", "outbox-pattern") + "\n## Log\n\n### 2027-01-02\n- [here] revise — caching\n")
        self.assertEqual([
            "Backend · open topic · 3 concepts covered",
            "Last: 2 Jan, here, revise — caching",
            "Before: nothing yet",
            "Covered so far: 3 (latest caching, 2 Jan, here)",
            "Weak (Quiz Player): none tested yet",
            "Next up: nothing planned",
        ], self.brief("backend"))
        self.answers("caching", "w")
        self.assertEqual(["Weak (Quiz Player): caching 0/1", "Next up: caching (weakest)"], self.brief("backend")[4:])

    def test_one_covered_concept_reads_right(self):
        self.topic("backend", "# Backend\n\n**Source**: open\n", "## Covered\n- 2027-01-01 · here · tracing\n", self.rows("tracing"))
        self.assertEqual("Backend · open topic · 1 concept covered", self.brief("backend")[0])

    def test_new_topic_with_nothing_done(self):
        self.topic("fresh", "# Fresh\n\n**Status**: active\n**Source**: drafted\n", "## M1 — One\n- [ ] M1.1 Do it\n", self.rows("a-thing") + "\n## Log\n")
        self.assertEqual([
            "Fresh · M1 One · 1 of 1 objective left", "Last: nothing yet", "Before: nothing yet", "Off-plan so far: none",
            "Weak (Quiz Player): none tested yet", "Next up: M1.1 Do it"], self.brief("fresh"))

    def test_tested_but_nothing_weak(self):
        self.answers("partitions", "r")
        self.assertEqual("Weak (Quiz Player): none of 1 tested", self.brief()[4])

    def test_backfilled_older_day_is_not_last(self):
        self.assertIn("tell me about brokers", self.brief()[1])
        self.assertNotIn("an old chat", "\n".join(self.brief()))

    def test_unreadable_bullet_is_shown_as_written(self):
        text = "studied brokers by hand " + "x" * 120
        self.write("learning/onboarding/Progress.md", self.read("learning/onboarding/Progress.md") + f"\n### 2027-01-06\n- {text}\n")
        self.assertEqual("Last: 6 Jan, " + text[:100] + "…", self.brief()[1])

    def add_log(self, text):
        self.write("learning/onboarding/Progress.md", self.read("learning/onboarding/Progress.md") + text)

    def test_a_day_heading_with_more_after_the_date_counts(self):
        self.add_log("\n### 2027-01-06 (evening)\n* [here] revise — partitions\n")
        self.assertEqual("Last: 6 Jan, here, revise — partitions", self.brief()[1])

    def test_entries_without_a_readable_day_are_reported(self):
        self.add_log("\n### 6 Jan 2027\n- [here] revise — partitions\n- [here] learn — covered: saga\n")
        self.assertIn("tell me about brokers", self.brief()[1])
        self.assertIn("2 log entries have no readable date", self.brief()[-1])
        self.add_log("\n## Other notes\n- not a session\n")
        self.assertIn("2 log entries have no readable date", self.brief()[-1])

    def test_a_revision_that_filed_something_new_names_everything(self):
        self.add_log("\n### 2027-01-06\n- [here] revise — partitions, brokers · off-plan: saga\n")
        self.assertEqual("Last: 6 Jan, here, revise — partitions, brokers, off-plan saga", self.brief()[1])

    def test_a_hand_edited_chat_log_does_not_stop_the_brief(self):
        for value in ("2027-01-05T10:05", "2027-01-05", "soon", ""):
            self.write("learning/chatgpt-log.md", f"# ChatGPT log\n\n**Last listed**: {value}\n\n{ln.CHAT_HEADER}\n|---|---|---|---|\n")
            self.assertEqual(6, len(self.brief()), value)

    def test_title_with_separators_and_long_concept_list(self):
        self.write("learning/onboarding/Progress.md", self.read("learning/onboarding/Progress.md") +
                   '\n### 2027-01-06\n- [ChatGPT] "a — b · c (x)" (1234abcd) — covered: a, b, c, d, e, f\n')
        self.assertEqual('Last: 6 Jan, ChatGPT, "a — b · c (x)" — a, b, c, d, +2 more', self.brief()[1])

    def test_session_with_only_off_plan(self):
        self.write("learning/onboarding/Progress.md", self.read("learning/onboarding/Progress.md") +
                   "\n### 2027-01-06\n- [here] learn — off-plan: saga\n")
        self.assertEqual("Last: 6 Jan, here, learn — off-plan saga", self.brief()[1])

    def test_before_and_after_the_planned_weeks(self):
        self.assertIn("starts 21 Dec", self.brief(today=date(2026, 12, 20))[0])
        self.assertIn("week 1 of 8", self.brief(today=date(2026, 12, 21))[0])
        self.assertIn("week 8 of 8", self.brief(today=date(2027, 2, 14))[0])
        self.assertIn("planned 8 weeks ended 14 Feb", self.brief(today=date(2027, 2, 15))[0])

    def test_every_module_closed(self):
        self.write("learning/onboarding/Study-Plan.md", "## M1 — Basics ✓\n- [x] M1.1 Explain a log\n")
        b = self.brief()
        self.assertEqual(("Onboarding · week 3 of 8 · every module is closed", "Next up: every module is closed"), (b[0], b[5]))

    def test_current_module_done_but_not_closed(self):
        self.write("learning/onboarding/Study-Plan.md", "## M1 — Basics\n- [x] M1.1 Explain a log\n\n## M2 — Two\n- [ ] M2.1 Next one\n")
        b = self.brief()
        self.assertIn("M1 Basics · 0 of 1 objective left", b[0])
        self.assertEqual("Next up: M2.1 Next one", b[5])

    def test_on_the_job_line(self):
        self.write("learning/onboarding/General.md", GENERAL + "**On the job from**: 2027-01-06\n")
        self.assertEqual(6, len(self.brief(today=date(2027, 1, 5))))
        b = self.brief()
        self.assertEqual("On the job: 1 of 2 · next J2 First small change merged", b[6])
        self.assertNotIn("J2", b[0] + b[5])

    def test_warnings(self):
        self.write("learning/chatgpt-log.md", "**Last listed**: 2026-12-28T04:00:00Z\n")
        self.assertEqual("ChatGPT last logged 9 days ago", self.brief()[-1])
        self.write("learning/chatgpt-log.md", "**Last listed**: 2026-12-31T04:00:00Z\n")
        self.assertEqual(6, len(self.brief()))
        self.write("learning/onboarding/General.md", GENERAL.replace("active", "paused"))
        self.assertEqual("topic paused", self.brief()[-1])

    def test_a_topic_fresh_from_the_templates_has_a_clean_brief(self):
        for name in ("general", "study-plan", "progress"):
            file = {"general": "General", "study-plan": "Study-Plan", "progress": "Progress"}[name]
            self.write(f"learning/new/{file}.md", (REPO / f"learning/_template/{name}.md").read_text(encoding="utf-8").replace("{Topic}", "New"))
        self.assertEqual([
            "New · no modules yet", "Last: nothing yet", "Before: nothing yet", "Off-plan so far: none",
            "Weak (Quiz Player): none tested yet", "Next up: nothing planned"], self.brief("new"))

    def test_unknown_topic_names_the_ones_there_are(self):
        with self.assertRaisesRegex(ValueError, "onboarding"):
            self.brief("nope")


class Rate(Fixture):
    def two_topics(self):
        la.add(self.root, "liskov", "h", "a stand-in must fit", "e", "here")
        la.alias(self.root, "liskov", "liskov-substitution")
        self.topic("a", "# A\n", "", self.rows("liskov", "untested"))
        self.topic("b", "# B\n", "", self.rows("liskov-substitution"))
        self.answers("liskov", "r", "r", "r", "r", day=2)

    def test_rate_writes_every_topic_and_alias(self):
        self.two_topics()
        got = ln.rate(self.root, "a", apply=True)
        self.assertEqual([{"concept": "liskov", "from": "—", "to": "solid", "right": 4, "total": 4, "topics": ["a", "b"],
                           "notes": ["learning/a/Notes/liskov.md", "learning/b/Notes/liskov-substitution.md"]}], got)
        for slug, name in (("a", "liskov"), ("b", "liskov-substitution")):
            self.assertIn(f"| {name} | M2 | solid | 2027-01-05 | Notes/{name}.md |", self.read(f"learning/{slug}/Progress.md"))

    def test_rate_creates_a_stub_note(self):
        self.two_topics()
        ln.rate(self.root, "a", apply=True)
        self.assertEqual([], health.learning_drift(self.root))
        note = self.read("learning/a/Notes/liskov.md")
        self.assertIn("a stand-in must fit", note)
        self.assertIn("see learning/anchors.md § liskov", note)
        self.assertNotIn("{", note)

    def test_stub_from_the_shipped_template_has_no_prompts_left(self):
        self.two_topics()
        self.write("learning/_template/note.md", (REPO / "learning/_template/note.md").read_text(encoding="utf-8"))
        ln.rate(self.root, "a", apply=True)
        note = self.read("learning/b/Notes/liskov-substitution.md")
        self.assertNotIn("{", note)
        self.assertIn("**Topic**: b · **Module**: M2", note)
        self.assertIn("see learning/anchors.md § liskov", note)

    def test_rate_never_touches_an_existing_note(self):
        self.two_topics()
        self.write("learning/a/Notes/liskov.md", "mine\n")
        ln.rate(self.root, "a", apply=True)
        self.assertEqual("mine\n", self.read("learning/a/Notes/liskov.md"))

    def test_rate_without_apply_writes_nothing(self):
        self.two_topics()
        before = self.read("learning/a/Progress.md")
        self.assertEqual("solid", ln.rate(self.root, "a", apply=False)[0]["to"])
        self.assertEqual(before, self.read("learning/a/Progress.md"))
        self.assertFalse((self.root / "learning/a/Notes").exists())

    def test_rate_leaves_untested_rows_and_the_log_alone(self):
        self.two_topics()
        self.write("learning/a/Progress.md", self.read("learning/a/Progress.md") + LOG)
        ln.rate(self.root, "a", apply=True)
        self.assertIn("| untested | M2 | — | — | — |", self.read("learning/a/Progress.md"))
        self.assertTrue(self.read("learning/a/Progress.md").endswith(LOG))

    def test_second_run_reports_nothing(self):
        self.two_topics()
        ln.rate(self.root, "a", apply=True)
        self.assertEqual([], ln.rate(self.root, "a", apply=True))

    def test_new_answer_with_the_same_rating_moves_the_date_quietly(self):
        self.two_topics()
        ln.rate(self.root, "a", apply=True)
        self.answers("liskov", "r", day=9)
        self.assertEqual([], ln.rate(self.root, "a", apply=True))
        self.assertIn("| solid | 2027-01-09 |", self.read("learning/a/Progress.md"))

    def noted(self, cell, slug="a"):
        """Rate a topic whose Note cell is `cell`: (the cell afterwards, the topic's files, the reported change)."""
        la.add(self.root, "liskov", "h", "w", "e", "here", replace=True)
        self.topic(slug, "# A\n", "", HEAD + f"| liskov | M2 | — | — |{cell}|\n")
        self.answers("liskov", "r", "r", "r", "r", day=2)
        got = ln.rate(self.root, slug, apply=True)
        row = next(l for l in self.read(f"learning/{slug}/Progress.md").splitlines() if l.startswith("| liskov"))
        files = sorted(str(p.relative_to(self.root / "learning" / slug)) for p in (self.root / "learning" / slug).rglob("*") if p.is_file())
        return row.split("|")[5].strip(), [f for f in files if f not in ("General.md", "Study-Plan.md", "Progress.md")], got[0]

    def test_rate_keeps_a_link_to_another_topics_note(self):
        self.write("learning/arch/Notes/liskov.md", "shared\n")
        self.assertEqual(("../arch/Notes/liskov.md", []), self.noted(" ../arch/Notes/liskov.md ")[:2])

    def test_rate_makes_no_file_from_a_cell_that_is_not_a_path(self):
        for i, cell in enumerate((" [[liskov]] ", " n/a ", " TBD ", " https://example.com/x ", " Notes/liskov ")):
            with self.subTest(cell=cell):
                self.assertEqual((cell.strip(), []), self.noted(cell, f"t{i}")[:2])

    def test_rate_fills_an_empty_cell_and_says_which_notes_it_made(self):
        for i, cell in enumerate(("", " — ")):
            with self.subTest(cell=cell):
                after, files, change = self.noted(cell, f"t{i}")
                self.assertEqual(("Notes/liskov.md", ["Notes/liskov.md"]), (after, files))
                self.assertEqual([f"learning/t{i}/Notes/liskov.md"], change["notes"][:1])


class ChatGptLog(Fixture):
    def test_state_without_a_log(self):
        self.assertEqual({"since": None, "projects_since": None, "marks": {}}, ln.chatgpt_state(self.root))

    def test_template_reads_as_empty(self):
        self.write("learning/_template/chatgpt-log.md", (REPO / "learning/_template/chatgpt-log.md").read_text(encoding="utf-8"))
        ln.chatgpt_mark(self.root, "6b15d2dd-1111", "One", "2027-01-05T10:00:00Z", "backend")
        self.assertEqual({"since": None, "projects_since": None, "marks": {"6b15d2dd-1111": "2027-01-05T10:00:00Z"}}, ln.chatgpt_state(self.root))

    def test_chat_title_with_a_pipe(self):
        ln.chatgpt_mark(self.root, "6b15d2dd-1111", "A | B\nC", "2027-01-05T10:00:00Z", "backend")
        self.assertEqual({"6b15d2dd-1111": "2027-01-05T10:00:00Z"}, ln.chatgpt_state(self.root)["marks"])
        self.assertIn("| 6b15d2dd-1111 | A / B C | 2027-01-05T10:00:00Z | backend |", self.read("learning/chatgpt-log.md"))

    def test_mark_twice_updates_one_row(self):
        ln.chatgpt_mark(self.root, "6b15d2dd-1111", "One", "2027-01-05T10:00:00Z", "backend")
        ln.chatgpt_mark(self.root, "6b15eeee-1111", "Two", "2027-01-05T10:00:00Z", "not learning")
        ln.chatgpt_mark(self.root, "6b15d2dd-1111", "One", "2027-01-06T10:00:00Z", "backend")
        self.assertEqual(1, self.read("learning/chatgpt-log.md").count("6b15d2dd"))
        self.assertEqual("2027-01-06T10:00:00Z", ln.chatgpt_state(self.root)["marks"]["6b15d2dd-1111"])

    def test_listed_is_stored_in_utc_and_never_moves_back(self):
        ln.chatgpt_listed(self.root, "2027-01-05T18:00:00+08:00")
        self.assertEqual("2027-01-05T10:00:00Z", ln.chatgpt_state(self.root)["since"])
        ln.chatgpt_mark(self.root, "6b15d2dd-1111", "One", "2027-01-05T10:00:00Z", "backend")
        ln.chatgpt_listed(self.root, "2027-01-04T10:00:00Z")
        self.assertEqual("2027-01-05T10:00:00Z", ln.chatgpt_state(self.root)["since"])

    def test_projects_have_their_own_date(self):
        ln.chatgpt_listed(self.root, "2027-01-05T10:00:00Z", "2026-11-01T00:00:00Z")       # projects could not be listed
        state = ln.chatgpt_state(self.root)
        self.assertEqual(("2027-01-05T10:00:00Z", "2026-11-01T00:00:00Z"), (state["since"], state["projects_since"]))
        ln.chatgpt_listed(self.root, "2027-01-05T10:00:00Z", "2027-01-05T10:00:00Z")       # the first date stands still
        self.assertEqual("2027-01-05T10:00:00Z", ln.chatgpt_state(self.root)["projects_since"])

    def test_listed_repairs_a_hand_edited_date(self):
        self.write("learning/chatgpt-log.md", f"# ChatGPT log\n\n**Last listed**:\n\n{ln.CHAT_HEADER}\n|---|---|---|---|\n| id1 | T | — | a |\n| id2 | T | 2027-01-05T10:00:00Z | a |\n")
        self.assertEqual({"since": None, "projects_since": None, "marks": {"id2": "2027-01-05T10:00:00Z"}}, ln.chatgpt_state(self.root))
        ln.chatgpt_listed(self.root, "2027-01-05T10:00:00Z", "2027-01-05T10:00:00Z")
        text = self.read("learning/chatgpt-log.md")
        self.assertIn("**Last listed**: 2027-01-05T10:00:00Z\n**Projects last listed**: 2027-01-05T10:00:00Z\n\n| Chat", text)

    def test_comment_marks_in_titles_hide_nothing(self):
        ln.chatgpt_mark(self.root, "id1", "What does <!-- do", "2027-01-05T10:00:00Z", "web")
        ln.chatgpt_mark(self.root, "id2", "and --> then", "2027-01-06T10:00:00Z", "web")
        self.assertEqual({"id1": "2027-01-05T10:00:00Z", "id2": "2027-01-06T10:00:00Z"}, ln.chatgpt_state(self.root)["marks"])

    def test_bad_time_is_refused(self):
        for bad in ("yesterday", "2027-01-05T10:00:00"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                ln.chatgpt_listed(self.root, bad)


class CommandLine(Fixture):
    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ln.main(["--root", str(self.root), *args])
        return code, out.getvalue(), err.getvalue()

    def test_anchor_round_trip(self):
        add = ("anchor", "add", "cqrs", "--hook", "two counters", "--wording", "w", "--example", "e", "--from", "here", "--alias", "split")
        self.assertEqual(0, self.run_cli(*add)[0])
        code, out, _ = self.run_cli("anchor", "get", "split", "ghost")
        self.assertEqual((0, ["anchors", "none"]), (code, [json.loads(l)["source"] for l in out.splitlines()]))
        code, out, err = self.run_cli(*add)
        self.assertEqual((1, ""), (code, out))
        self.assertEqual("cqrs already has the anchor: two counters\n", err)
        self.assertEqual(0, self.run_cli("anchor", "alias", "cqrs", "read side")[0])
        self.assertEqual(0, self.run_cli("anchor", "seen", "cqrs", "2027-01-01 ChatGPT used a bank")[0])
        self.assertEqual(1, self.run_cli("anchor", "freeze", "ghost", "ghost")[0])

    def test_brief_rate_and_chatgpt(self):
        self.assertIn("Onboarding", self.run_cli("brief", "onboarding")[1])
        self.assertEqual((1, ""), self.run_cli("brief", "nope")[:2])
        self.assertEqual("[]\n", self.run_cli("rate", "--topic", "onboarding", "--apply")[1])
        self.assertEqual(0, self.run_cli("chatgpt", "mark", "--id", "6b15", "--title", "T", "--last", "2027-01-05T10:00:00Z", "--topic", "x")[0])
        self.assertEqual(0, self.run_cli("chatgpt", "listed", "--at", "2027-01-05T10:00:00Z")[0])
        self.assertEqual({"since": "2027-01-05T10:00:00Z", "projects_since": None, "marks": {"6b15": "2027-01-05T10:00:00Z"}},
                         json.loads(self.run_cli("chatgpt", "state")[1]))


if __name__ == "__main__":
    unittest.main()
