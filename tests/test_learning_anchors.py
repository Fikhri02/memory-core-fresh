"""Tests for mcp-spike/learning_anchors.py — one remembered example per concept. Stdlib only."""

import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "mcp-spike"))

import learning_anchors as la  # noqa: E402

SHAPES = """---
title: Shapes
---
# Shapes

## L — Liskov Substitution

> **Remember it: the relief barista** — a stand-in must serve the whole menu.

```csharp
class Drink { }
```

## I — Interface Segregation

Small interfaces.

## Memory hooks

- **Liskov** — the relief barista: same menu, same cup
- **Open/closed** — add a shelf, don't saw the cupboard
"""

PATTERNS = """# Patterns

## Sagas

Text.

## Two-phase commit

> **Remember it: everyone signs or nobody does** — the notary
> waits for every signature.

## Memory hooks

- **Sagas**: a relay race = pass the baton, or run back
- **Outbox**: the office out-tray = written once, posted later
- **Broker basics**: a post office = sorting, then delivery
- **Broker topics**: labelled pigeonholes = one per subject

```markdown
- **Fenced**: never read this
```
"""

DI = """# DI

## Memory hooks

- **DI lifetimes** — wall clock (singleton), shared pot (scoped), paper cup (transient)
"""

OWASP = """# Security list

## Memory hooks

| Hook | What it holds |
|---|---|
| **"Guard every door"** | Broken access control: check each request |
| **"Salt the soup"** | Password storage |
"""


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.write("knowledge/oop/shapes.md", SHAPES)
        self.write("knowledge/msg/patterns.md", PATTERNS)
        self.write("knowledge/di/di.md", DI)
        self.write("knowledge/security/owasp.md", OWASP)
        self.write("knowledge/practice/2027-01-01-signal-hub.md", "# Signal hub\n")

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def file(self):
        return (self.root / "learning/anchors.md").read_text(encoding="utf-8")


class Words(unittest.TestCase):
    def test_norm(self):
        self.assertEqual("liskov substitution", la.norm("L — Liskov Substitution"))
        self.assertEqual("outbox pattern", la.norm("outbox-pattern"))
        self.assertEqual("csharp 10", la.norm("C# 10"))

    def test_plural_s_is_dropped_but_not_from_short_or_double_s_words(self):
        self.assertEqual({"saga", "class", "dns"}, set(la.tokens("Sagas class DNS")))


class Lookup(Fixture):
    def test_full_match_either_way(self):
        for term in ("Liskov substitution", "liskov", "LISKOV"):
            with self.subTest(term=term):
                r = la.get(self.root, term)
                self.assertEqual(("knowledge", "the relief barista: same menu, same cup"), (r["source"], r["hook"]))
                self.assertEqual("knowledge/oop/shapes.md § L — Liskov Substitution", r["example"])
                self.assertEqual([], r["candidates"])
        self.assertEqual("knowledge", la.get(self.root, "outbox-pattern")["source"])

    def test_partial_match_says_so(self):
        self.assertEqual("exact", la.get(self.root, "outbox")["match"])
        self.assertEqual("partial", la.get(self.root, "outbox pattern")["match"])

    def test_plural_label_is_found(self):
        self.assertIn("relay race", la.get(self.root, "saga pattern")["hook"])

    def test_callout_is_keyed_by_its_heading_and_read_whole(self):
        r = la.get(self.root, "two phase commit")
        self.assertEqual("knowledge", r["source"])
        self.assertEqual("everyone signs or nobody does — the notary waits for every signature.", r["hook"])
        self.assertEqual("none", la.get(self.root, "everyone signs")["source"])

    def test_owasp_row_is_keyed_by_what_it_holds(self):
        self.assertEqual('"Guard every door"', la.get(self.root, "broken access")["hook"])

    def test_several_matches_are_candidates(self):
        r = la.get(self.root, "broker")
        self.assertEqual(("knowledge", ""), (r["source"], r["hook"]))
        self.assertEqual(["Broker basics", "Broker topics"], [c["label"] for c in r["candidates"]])

    def test_note_named_like_the_term_wins_a_tie(self):
        self.write("knowledge/msg/broker.md", "# Broker\n\n## Memory hooks\n\n- **Broker rules**: queue up = wait your turn\n")
        self.assertEqual("queue up = wait your turn", la.get(self.root, "broker")["hook"])

    def test_near_match_is_offered_not_assumed(self):
        r = la.get(self.root, "Transient di")
        self.assertEqual(("near", ""), (r["source"], r["hook"]))
        self.assertEqual(["DI lifetimes"], [c["label"] for c in r["candidates"]])

    def test_note_section_is_the_last_resort(self):
        r = la.get(self.root, "interface segregation")
        self.assertEqual(("section", ""), (r["source"], r["hook"]))
        self.assertEqual("knowledge/oop/shapes.md § I — Interface Segregation", r["example"])

    def test_practice_notes_are_not_sections(self):
        self.assertEqual("none", la.get(self.root, "signal hub")["source"])

    def test_unknown_or_empty_term(self):
        for term in ("signalr", "", "???"):
            with self.subTest(term=term):
                r = la.get(self.root, term)
                self.assertEqual(("none", "", []), (r["source"], r["hook"], r["candidates"]))

    def test_hooks_inside_code_fences_are_ignored(self):
        self.assertEqual("none", la.get(self.root, "fenced")["source"])

    def test_no_knowledge_folder(self):
        with tempfile.TemporaryDirectory() as empty:
            self.assertEqual("none", la.get(Path(empty), "liskov")["source"])


class Writing(Fixture):
    def test_anchor_file_beats_knowledge(self):
        a = la.freeze(self.root, "liskov", "Liskov", wording="works anywhere its base does", today="2027-01-01")
        self.assertEqual("the relief barista: same menu, same cup", a.hook)
        self.assertIn("frozen 2027-01-01", a.from_)
        r = la.get(self.root, "liskov")
        self.assertEqual(("anchors", "works anywhere its base does"), (r["source"], r["wording"]))

    def test_freezing_keeps_the_typed_term_and_the_heading_as_aliases(self):
        la.freeze(self.root, "liskov", "lsp rule liskov")
        for term in ("lsp rule liskov", "Liskov substitution"):
            self.assertEqual(("anchors", "exact"), (la.get(self.root, term)["source"], la.get(self.root, term)["match"]))

    def test_freezing_twice_changes_nothing(self):
        la.freeze(self.root, "liskov", "Liskov")
        before = self.file()
        la.freeze(self.root, "liskov", "Liskov")
        self.assertEqual(before, self.file())

    def test_freezing_an_ambiguous_term_needs_a_ref(self):
        with self.assertRaises(ValueError):
            la.freeze(self.root, "broker", "broker")
        self.assertIn("pigeonholes", la.freeze(self.root, "broker", "broker", ref="Broker topics").hook)

    def test_freezing_something_unknown_fails(self):
        with self.assertRaises(ValueError):
            la.freeze(self.root, "signalr", "signalr")

    def test_freeze_of_a_broader_hook_keeps_its_name_out(self):
        a = la.freeze(self.root, "transient-di", "transient di", ref="DI lifetimes")
        self.assertIn("paper cup", a.hook)
        self.assertEqual((), a.aliases)                                  # "DI lifetimes" is a wider concept
        self.assertEqual("di-lifetimes", la.get(self.root, "DI lifetimes")["id"])

    def test_two_entries_with_one_name_the_first_wins(self):
        (self.root / "learning").mkdir(exist_ok=True)
        (self.root / la.ANCHORS).write_text("# Anchors\n\n## saga\n- **Hook**: first\n\n## saga\n- **Hook**: second\n", encoding="utf-8")
        la.alias(self.root, "saga", "sagas rule")
        text = (self.root / la.ANCHORS).read_text(encoding="utf-8")
        self.assertEqual(("first", 1, 1), (la.load(self.root)["saga"].hook, text.count("first"), text.count("second")))

    def test_partial_anchor_is_found_before_a_fresh_example(self):
        la.add(self.root, "cqrs-pattern", "two counters", "w", "e", "here")
        r = la.get(self.root, "cqrs")
        self.assertEqual(("anchors", "two counters", "partial"), (r["source"], r["hook"], r["match"]))

    def test_exact_hook_beats_a_broader_anchor(self):
        la.add(self.root, "broker", "a shop", "w", "e", "here", distinct=True)
        self.assertIn("pigeonholes", la.get(self.root, "broker topics")["hook"])

    def test_add_refuses_id_alias_and_knowledge_hook(self):
        la.add(self.root, "cqrs", "two counters", "w", "e", "here")
        la.alias(self.root, "cqrs", "command query split")
        before = self.file()
        for id in ("cqrs", "command-query-split", "liskov-substitution", "two-phase-commit"):
            with self.subTest(id=id), self.assertRaises(la.AnchorExists):
                la.add(self.root, id, "bird and penguin", "w", "e", "ChatGPT")
        self.assertEqual(before, self.file())

    def test_near_and_section_matches_do_not_block_add(self):
        la.add(self.root, "interface-segregation", "one key per door", "w", "e", "here")
        self.assertEqual("one key per door", la.get(self.root, "interface segregation")["hook"])

    def test_distinct_skips_only_the_knowledge_check(self):
        la.add(self.root, "outbox-mail", "a different thing", "w", "e", "here", distinct=True)
        with self.assertRaises(la.AnchorExists):
            la.add(self.root, "outbox-mail", "again", "w", "e", "here", distinct=True)

    def test_replace_keeps_the_old_anchor(self):
        la.add(self.root, "cqrs", "two counters", "w", "e1", "here")
        a = la.add(self.root, "cqrs", "two doors", "w", "e2", "here", replace=True, today="2027-01-02")
        self.assertEqual(("two doors", ("earlier anchor until 2027-01-02: two counters (e1)",)), (a.hook, a.seen))

    def test_replacing_an_unfrozen_knowledge_hook_records_it(self):
        a = la.add(self.root, "liskov", "bird and penguin", "w", "e", "here", replace=True, today="2027-01-02")
        self.assertIn("the relief barista", a.seen[0])
        self.assertEqual("bird and penguin", la.get(self.root, "Liskov substitution")["hook"])

    def test_alias_of_another_concept_is_refused(self):
        la.add(self.root, "cqrs", "two counters", "w", "e", "here")
        la.add(self.root, "event-sourcing", "a ledger", "w", "e", "here")
        before = self.file()
        with self.assertRaises(la.AnchorExists):
            la.alias(self.root, "event-sourcing", "CQRS")
        with self.assertRaises(la.AnchorExists):
            la.add(self.root, "read-model", "h", "w", "e", "here", aliases=["cqrs"])
        self.assertEqual(before, self.file())

    def test_alias_only_entry_still_finds_the_knowledge_hook(self):
        la.alias(self.root, "outbox-pattern", "tray")
        r = la.get(self.root, "tray")
        self.assertEqual(("knowledge", "outbox-pattern"), (r["source"], r["id"]))
        self.assertIn("out-tray", la.freeze(self.root, "outbox-pattern", "tray").hook)
        self.assertEqual(("tray",), la.load(self.root)["outbox-pattern"].aliases[:1])

    def test_seen_elsewhere_adds_lines(self):
        la.add(self.root, "cqrs", "two counters", "w", "e", "here")
        la.seen(self.root, "cqrs", "2027-01-01 ChatGPT used a library")
        self.assertEqual(2, len(la.seen(self.root, "cqrs", "2027-01-02 ChatGPT used a bank").seen))
        with self.assertRaises(ValueError):
            la.seen(self.root, "nothing", "x")

    def test_pipe_newline_and_unknown_lines_survive_a_rewrite(self):
        la.add(self.root, "cqrs", "a | b\nc", "w", "e", "here")
        p = self.root / "learning/anchors.md"
        p.write_text(self.file().rstrip("\n") + "\n- **Mine**: keep me\n\nA loose line.\n", encoding="utf-8")
        la.alias(self.root, "cqrs", "split")
        la.add(self.root, "saga-x", "h", "w", "e", "here", distinct=True)
        self.assertIn("- **Mine**: keep me\n\nA loose line.", self.file())
        self.assertEqual("a | b c", la.load(self.root)["cqrs"].hook)

    def test_template_has_no_entries(self):
        self.write("learning/anchors.md", (REPO / "learning/_template/anchors.md").read_text(encoding="utf-8"))
        self.assertEqual({}, la.load(self.root))
        la.add(self.root, "cqrs", "two counters", "w", "e", "here")
        self.assertEqual(["cqrs"], list(la.load(self.root)))

    def test_missing_file_is_empty(self):
        self.assertEqual({}, la.load(self.root))


if __name__ == "__main__":
    unittest.main()
