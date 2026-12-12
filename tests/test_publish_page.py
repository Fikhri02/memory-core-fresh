"""Tests for mcp-spike/publish_page.py — page validation and the live/confidential rules. Stdlib only."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mcp-spike"))

import publish_page as pp  # noqa: E402

CONFIDENTIAL = """# test list
projects: [acme-pos, acme-pos-admin, acme-middleware, acmecare, acmeoms, acmecms,
           acme-trade-in, acme-warehouse-app, depot-sale-local-server, acme-deploy, acme-membership-app]
ecosystems: [acme-pos]
patterns: ["acme*"]
"""

GOOD_YAML = """title: Demo page
description: One sentence.
icon: book
live: false
created: 2026-11-20
updated: 2026-11-20
category: Study
"""


def write(root: Path, rel: str, text: str) -> Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    return p


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for slug in ("demoapp", "acme-pos", "acmecms", "acme-deploy"):
            (self.root / "project-management" / slug).mkdir(parents=True)
        write(self.root, "journal/confidential.yaml", CONFIDENTIAL)

    def tearDown(self):
        self.tmp.cleanup()


class ConfidentialCases(Fixture):
    # (path, meta, body, eligible, reason)
    CASES = [
        ("journal/daily/2026/2026-11-20.md", {}, "", True, None),
        ("knowledge/oop/solid.md", {"project": "demoapp"}, "", True, None),
        ("knowledge/oop/x.md", {"project": "acmecms"}, "", False, "acmecms is confidential"),
        ("knowledge/x.md", {"project": "ghost"}, "", False, "project ghost not found on this laptop"),
        ("knowledge/x.md", {"tags": ["confidential"]}, "", False, "tagged confidential"),
        ("knowledge/x.md", {"ecosystem": "acme-pos"}, "", False, "acme-pos is confidential"),
        ("project-management/acme-pos/Notes/a.md", {}, "", False, "acme-pos is confidential"),
        ("project-management/acme-foo/Notes/a.md", {}, "", False, "acme-foo is confidential"),
        ("project-management/demoapp/Notes/a.md", {}, "", True, None),
        ("pages/deploy-map/page.yaml", {"project": "acme-deploy"}, "", False, "acme-deploy is confidential"),
        ("project-management/demoapp/General.md", {}, "", False, "agent store"),
        ("notes/foo.md", {}, "", False, "agent store"),
        ("journal/daily/2026/2026-11-21.md", {}, "Fixed [[acmecms]] sign-in", False,
         "links to acmecms, which is confidential"),
        ("journal/daily/2026/2026-11-22.md", {}, "See [x](../../../project-management/acme-pos/General.md)", False,
         "links to acme-pos, which is confidential"),
        ("knowledge/x.md", {}, "Built on [[demoapp]]", True, None),
    ]

    def test_confidential_cases(self):
        for rel, meta, body, eligible, reason in self.CASES:
            with self.subTest(rel=rel, meta=meta, body=body):
                got_eligible, _blocked, got_reason = pp.live_status(self.root, rel, meta, body)
                self.assertEqual((eligible, reason), (got_eligible, got_reason))

    def test_missing_list_blocks_everything(self):
        (self.root / "journal/confidential.yaml").unlink()
        self.assertEqual((False, True, "confidential list missing"),
                         pp.live_status(self.root, "journal/daily/2026/2026-11-20.md", {}, ""))

    def test_agent_store_is_not_blocked_just_unavailable(self):
        self.assertEqual((False, False, "agent store"),
                         pp.live_status(self.root, "notes/foo.md", {}, ""))


class ReviewFixes(Fixture):
    """Final-review findings C2, C3, I1 — the same rules the app's C# side enforces."""

    def check(self, rel, text):
        write(self.root, rel, text)
        return pp.check_live(self.root, rel)

    def test_unindented_block_list_written_by_the_app_parses(self):
        self.assertEqual(["pos", "bug"], pp.parse_simple_yaml("tags:\n- pos\n- bug\n")["tags"])

    def test_app_written_frontmatter_on_an_acme_note_is_blocked(self):
        r = self.check("knowledge/pos.md", "---\ntitle: Crash\nproject: acme-pos\ntags:\n- pos\n---\nx\n")
        self.assertEqual({"ok": False, "errors": ["acme-pos is confidential"], "url": None}, r)

    def test_unreadable_frontmatter_blocks(self):
        r = self.check("knowledge/bad.md", "---\ntitle: Crash\nthis line is junk\nproject: acme-pos\n---\nx\n")
        self.assertEqual(["frontmatter unreadable"], r["errors"])
        self.assertFalse(r["ok"])

    def test_prose_between_rules_is_not_frontmatter(self):
        r = self.check("knowledge/hr.md", "---\nJust a sentence.\n---\nMore\n")
        self.assertTrue(r["ok"])

    def test_names_match_ignoring_case_and_separators(self):
        for name in ("Acme-POS", "AcmePosAdmin", "acme pos admin", "DEPOT-SALE-LOCAL-SERVER"):
            with self.subTest(name=name):
                self.assertTrue(pp.live_status(self.root, "knowledge/a.md", {"project": name}, "")[1])
        self.assertEqual("links to Acme-POS, which is confidential",
                         pp.live_status(self.root, "knowledge/a.md", {}, "see [[Acme-POS]]")[2])

    def test_project_key_needs_the_exact_folder_name(self):
        self.assertEqual("project DemoApp not found on this laptop",
                         pp.live_status(self.root, "knowledge/a.md", {"project": "DemoApp"}, "")[2])


class ValidatePage(Fixture):
    def page(self, slug="demo", html="<html><body><h1>Hi</h1></body></html>", yaml=GOOD_YAML):
        if html is not None:
            write(self.root, f"pages/{slug}/index.html", html)
        if yaml is not None:
            write(self.root, f"pages/{slug}/page.yaml", yaml)

    def test_valid_page_passes(self):
        self.page()
        self.assertEqual({"ok": True, "errors": [], "warnings": [], "url": "http://localhost:4870/pages/demo"},
                         pp.validate_page(self.root, "demo"))

    def test_bad_slug(self):
        r = pp.validate_page(self.root, "Bad_Slug")
        self.assertFalse(r["ok"])
        self.assertIn("slug", r["errors"][0])

    def test_missing_index(self):
        self.page(html=None)
        r = pp.validate_page(self.root, "demo")
        self.assertIn("index.html missing", r["errors"])

    def test_over_2mb(self):
        self.page(html="<html>" + "x" * (2 * 1024 * 1024) + "</html>")
        r = pp.validate_page(self.root, "demo")
        self.assertIn("index.html over 2 MB", r["errors"])

    def test_relative_src_rejected(self):
        self.page(html='<img src="logo.png"><script src="https://cdnjs.cloudflare.com/x.js"></script>'
                       '<img src="data:image/png;base64,AA"><a href="#top">t</a><a href="mailto:a@b.c">m</a>')
        r = pp.validate_page(self.root, "demo")
        self.assertEqual(["relative reference not allowed: logo.png"], r["errors"])

    def test_page_yaml_missing_required_key(self):
        self.page(yaml="title: Demo\nlive: false\ncreated: 2026-11-20\nupdated: 2026-11-20\n")
        r = pp.validate_page(self.root, "demo")
        self.assertIn("page.yaml missing key: description", r["errors"])

    def test_live_true_on_confidential_page_fails(self):
        self.page(yaml=GOOD_YAML.replace("live: false", "live: true") + "project: acme-deploy\n")
        r = pp.validate_page(self.root, "demo")
        self.assertIn("live not allowed: acme-deploy is confidential", r["errors"])


class Categories(ValidatePage):
    def other(self, slug, category):
        self.page(slug=slug, yaml=GOOD_YAML.replace("category: Study", f"category: {category}"))

    def test_no_category_warns_but_passes(self):
        self.page(yaml=GOOD_YAML.replace("category: Study\n", ""))
        r = pp.validate_page(self.root, "demo")
        self.assertTrue(r["ok"])
        self.assertIn("no category", r["warnings"][0])

    def test_case_spacing_and_spelling_variants_warn(self):
        self.other("watch-1", "Tech Watch")
        for variant in ("tech watch", "Tech-Watch", "Tech Wacth"):
            self.other("demo", variant)
            r = pp.validate_page(self.root, "demo")
            self.assertTrue(r["ok"], variant)
            self.assertEqual(1, len(r["warnings"]), variant)
            self.assertIn("looks like the existing 'Tech Watch'", r["warnings"][0])

    def test_same_or_new_name_is_quiet(self):
        self.other("watch-1", "Tech Watch")
        for name in ("Tech Watch", "Tech  Watch", "Maps"):
            self.other("demo", name)
            self.assertEqual([], pp.validate_page(self.root, "demo")["warnings"], name)

    def test_a_page_is_not_compared_with_itself(self):
        self.other("demo", "tech watch")
        self.assertEqual([], pp.validate_page(self.root, "demo")["warnings"])

    def test_category_list_counts_pages_most_used_first(self):
        self.other("a", "Tech Watch")
        self.other("b", "Tech Watch")
        self.other("c", "Maps")
        self.page(slug="d", yaml=GOOD_YAML.replace("category: Study\n", ""))
        self.assertEqual([{"name": "Tech Watch", "pages": 2}, {"name": "Maps", "pages": 1}],
                         pp.list_categories(self.root)["categories"])


class ValidateHtmlNote(Fixture):
    def test_good_html_note_passes(self):
        write(self.root, "knowledge/dotnet/stepper.html", "<title>S</title><p>x</p>")
        self.assertEqual({"ok": True, "errors": [], "url": "http://localhost:4870/notes/knowledge/dotnet/stepper.html"},
                         pp.validate_html_note(self.root, "knowledge/dotnet/stepper.html"))

    def test_html_note_rules(self):
        write(self.root, "knowledge/a/rel.html", '<img src="pic.png">')
        self.assertEqual(["relative reference not allowed: pic.png"], pp.validate_html_note(self.root, "knowledge/a/rel.html")["errors"])
        write(self.root, "knowledge/a/big.html", "x" * (2 * 1024 * 1024 + 1))
        self.assertIn("over 2 MB", pp.validate_html_note(self.root, "knowledge/a/big.html")["errors"])
        write(self.root, "notes/a.html", "<p>x</p>")
        self.assertIn("HTML notes live under knowledge/ or journal/", pp.validate_html_note(self.root, "notes/a.html")["errors"])
        self.assertIn("not found", pp.validate_html_note(self.root, "knowledge/none.html")["errors"])


class SimpleYaml(unittest.TestCase):
    def test_flow_list_across_lines_and_scalars(self):
        got = pp.parse_simple_yaml(CONFIDENTIAL + 'live: true\nicon: "book"\nproject: null\ntags:\n  - a\n  - b\n')
        self.assertEqual("acme-membership-app", got["projects"][-1])
        self.assertEqual(["acme*"], got["patterns"])
        self.assertIs(True, got["live"])
        self.assertEqual("book", got["icon"])
        self.assertIsNone(got["project"])
        self.assertEqual(["a", "b"], got["tags"])

    def test_split_frontmatter(self):
        meta, body = pp.split_frontmatter("---\ntitle: X\nlive: false\n---\n# X\n")
        self.assertEqual({"title": "X", "live": False}, meta)
        self.assertEqual("# X\n", body)

    def test_horizontal_rule_is_not_frontmatter(self):
        meta, body = pp.split_frontmatter("---\n\nText\n")
        self.assertEqual({}, meta)
        self.assertEqual("---\n\nText\n", body)


class StrictScalars(unittest.TestCase):
    """The app reads page.yaml and frontmatter with a real YAML parser (YamlDotNet), so the checker must
    reject what that parser rejects. Cases were checked against a real YAML parser (Ruby Psych)."""

    def parse(self, value):
        return pp.parse_simple_yaml(f"k: {value}\n")["k"]

    def test_plain_values_a_real_parser_accepts(self):
        for v in ("C# 15 unions", "https://x.y/z", "It's fine", "a,b", "50% off", "key:value", "Tech Watch"):
            with self.subTest(v=v):
                self.assertEqual(v, self.parse(v))

    def test_colon_space_or_trailing_colon_is_rejected(self):
        for v in ("A scan of 2026 (12 themes): agents won", "Ends with colon:", "x: y"):
            with self.subTest(v=v), self.assertRaisesRegex(pp.YamlError, "quote"):
                self.parse(v)

    def test_space_hash_is_rejected_because_it_silently_cuts_the_value(self):
        with self.assertRaisesRegex(pp.YamlError, "comment"):
            self.parse("a #b")

    def test_leading_indicator_is_rejected(self):
        for v in ("& anchor", "*alias", "!tag", "| pipe", "> fold", "%pct", "@at", "`tick", "{a", "- item", "? q"):
            with self.subTest(v=v), self.assertRaisesRegex(pp.YamlError, "quote"):
                self.parse(v)

    def test_quoted_values(self):
        self.assertEqual("A: b", self.parse("'A: b'"))
        self.assertEqual("A: b", self.parse('"A: b"'))
        self.assertEqual("It's", self.parse("'It''s'"))
        self.assertEqual('say "hi"', self.parse('"say \\"hi\\""'))
        self.assertEqual("a #b", self.parse("'a #b'"))

    def test_broken_quotes_are_rejected(self):
        for v in ("'It's'", '"Foo" bar', "'open"):
            with self.subTest(v=v), self.assertRaises(pp.YamlError):
                self.parse(v)

    def test_page_yaml_with_colon_in_description_fails_validation(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            write(root, "pages/demo/index.html", "<html><body>Hi</body></html>")
            write(root, "pages/demo/page.yaml", GOOD_YAML.replace("One sentence.", "Twelve themes): agents won."))
            r = pp.validate_page(root, "demo")
            self.assertFalse(r["ok"])
            self.assertTrue(any(e.startswith("page.yaml unreadable: line 2") for e in r["errors"]), r["errors"])

    def test_frontmatter_a_real_parser_rejects_is_unreadable(self):
        meta, _ = pp.split_frontmatter("---\ntitle: Review: evidence packs\nlive: true\n---\n# X\n")
        self.assertIsNone(meta)


if __name__ == "__main__":
    unittest.main()
