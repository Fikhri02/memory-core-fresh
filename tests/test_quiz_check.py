"""Tests for mcp-spike/quiz_check.py — the quiz/v1 file checker. Stdlib only."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mcp-spike"))

import quiz_check as qc  # noqa: E402

CONFIDENTIAL = """projects: [acme-pos, acmecms, acme-deploy]
ecosystems: [acme-pos]
patterns: ["acme*"]
"""

Q = {
    "mcq": {"format": "mcq", "prompt": "p", "why": "w", "options": ["a", "b"], "answer": 0},
    "multi": {"format": "multi", "prompt": "p", "why": "w", "options": ["a", "b", "c"], "answers": [0, 2]},
    "pairs": {"format": "pairs", "prompt": "p", "why": "w", "pairs": [["S", "one reason"], ["O", "extend"]]},
    "cloze": {"format": "cloze", "prompt": "p", "why": "w", "text": "dotnet ef migrations {{script}}"},
    "wordbank": {"format": "wordbank", "prompt": "p", "why": "w", "text": "a {{proxy}} in front", "distractors": ["db"]},
    "recall": {"format": "recall", "prompt": "p", "why": "w", "modelAnswer": "m"},
    "parsons": {"format": "parsons", "prompt": "p", "why": "w", "lines": ["a();", "b();"], "language": "csharp"},
    "categorise": {"format": "categorise", "prompt": "p", "why": "w", "groups": ["G1", "G2"],
                   "items": [{"text": "x", "group": "G1"}, {"text": "y", "group": "G2"}]},
    "predict": {"format": "predict", "prompt": "p", "why": "w", "code": "x", "language": "csharp", "answerText": "A B"},
    "bug": {"format": "bug", "prompt": "p", "why": "w", "code": "a\nb\nc", "bugLines": [2]},
    "scenario": {"format": "scenario", "prompt": "p", "why": "w", "rubric": ["one", "two"]},
}


def quiz(questions, **extra):
    return {"schema": "quiz/v1", "id": "t-quiz", "title": "T", "created": "2026-11-21", "questions": questions, **extra}


def q(fmt, qid=None, **over):
    d = dict(Q[fmt])
    d["id"] = qid or f"t-{fmt}"
    d.update(over)
    return d


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.write("journal/confidential.yaml", CONFIDENTIAL)
        self.write("knowledge/senior/solid.md", "---\ntitle: SOLID\n---\n# SOLID\n")
        self.write("knowledge/interview-prep/bigco.md", "---\ntitle: D\ntags: [interview, confidential]\n---\nx\n")

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    def check(self, data, rel="quiz/topics/t.json"):
        self.write(rel, json.dumps(data))
        return qc.validate_quiz(self.root, rel)


class Valid(Fixture):
    def test_valid_quiz_with_every_format_passes(self):
        r = self.check(quiz([q(f) for f in Q]))
        self.assertEqual({"ok": True, "errors": [], "warnings": []}, r)


class RequiredFields(Fixture):
    CASES = [
        ("mcq", {"options": []}, "options"),
        ("mcq", {"answer": 5}, "answer"),
        ("multi", {"answers": [0, 9]}, "answers"),
        ("pairs", {"pairs": []}, "pairs"),
        ("cloze", {"text": "no blanks here"}, "text"),
        ("wordbank", {"distractors": None}, "distractors"),
        ("recall", {"modelAnswer": ""}, "modelAnswer"),
        ("parsons", {"lines": ["only one"]}, "lines"),
        ("categorise", {"items": [{"text": "x", "group": "Nope"}]}, "items"),
        ("predict", {"answerText": None}, "answer"),
        ("bug", {"bugLines": [7]}, "bugLines"),
        ("scenario", {"rubric": []}, "rubric"),
        ("mcq", {"why": ""}, "why"),
    ]

    def test_required_fields_per_format(self):
        for fmt, over, field in self.CASES:
            with self.subTest(fmt=fmt, field=field):
                r = self.check(quiz([q(fmt, **over)]))
                self.assertFalse(r["ok"])
                self.assertEqual(1, len(r["errors"]), r["errors"])
                self.assertIn(f"t-{fmt}", r["errors"][0])
                self.assertIn(field, r["errors"][0])

    def test_unknown_format(self):
        r = self.check(quiz([{"id": "x-1", "format": "essay", "prompt": "p", "why": "w"}]))
        self.assertIn("unknown format", r["errors"][0])


class SchemaAndIds(Fixture):
    def test_wrong_schema(self):
        r = self.check({**quiz([q("mcq")]), "schema": "quiz/v0"})
        self.assertIn("schema must be quiz/v1", r["errors"])

    def test_duplicate_id_in_file(self):
        r = self.check(quiz([q("mcq", "dup-1"), q("recall", "dup-1")]))
        self.assertIn("duplicate question id dup-1", r["errors"])

    def test_id_used_by_another_quiz_file(self):
        self.write("quiz/topics/other.json", json.dumps(quiz([q("mcq", "solid-ocp-02")], id="other")))
        r = self.check(quiz([q("mcq", "solid-ocp-02")]))
        self.assertTrue(self.check(quiz([q("mcq", "solid-ocp-02")]))["ok"])  # identical copy is fine
        r = self.check(quiz([q("mcq", "solid-ocp-02", prompt="changed")]))
        self.assertIn("question id solid-ocp-02 already used in quiz/topics/other.json with different content", r["errors"])

    def test_review_copy_with_identical_content_is_allowed(self):
        same = q("mcq", "solid-ocp-02")
        self.write("quiz/topics/other.json", json.dumps(quiz([same], id="other")))
        self.assertTrue(self.check(quiz([dict(same)]), rel="quiz/daily/2026-11-23.json")["ok"])

    def test_results_folder_is_ignored_for_id_clashes(self):
        self.write("quiz/results/t-quiz/2026.json", json.dumps({"answers": [{"questionId": "t-mcq"}], "questions": [{"id": "t-mcq"}]}))
        self.assertTrue(self.check(quiz([q("mcq")]))["ok"])

    def test_unreadable_json(self):
        self.write("quiz/topics/bad.json", "{ not json")
        self.assertFalse(qc.validate_quiz(self.root, "quiz/topics/bad.json")["ok"])


class Confidential(Fixture):
    def test_confidential_project_slug_whole_word(self):
        r = self.check(quiz([q("recall", prompt="What broke in acmecms sign-in?")]))
        self.assertIn("t-recall names confidential acmecms", r["errors"])
        for text in ("an acme of skill", "acmes", "acme-ish"):
            with self.subTest(text=text):
                self.assertTrue(self.check(quiz([q("recall", prompt=text)]))["ok"])

    def test_confidential_source_needs_confidential_tag(self):
        r = self.check(quiz([q("recall", source="bigco")]))
        self.assertIn("t-recall cites confidential note bigco; tag the quiz confidential", r["errors"])
        ok = self.check(quiz([q("recall", source="bigco", prompt="the acmecms upgrade")], tags=["confidential"]))
        self.assertTrue(ok["ok"], ok)

    def test_plain_source_is_fine(self):
        self.assertTrue(self.check(quiz([q("mcq", source="solid")]))["ok"])

    def test_missing_confidential_list_blocks(self):
        (self.root / "journal/confidential.yaml").unlink()
        self.assertIn("confidential list missing", self.check(quiz([q("mcq")]))["errors"])


class ShippedConfidentialList(Fixture):
    def test_the_list_in_this_repo_is_readable(self):
        shipped = Path(__file__).resolve().parents[1] / "journal" / "confidential.yaml"
        self.write("journal/confidential.yaml", shipped.read_text())
        self.assertEqual({"ok": True, "errors": [], "warnings": []}, self.check(quiz([q("mcq")])))


class Concepts(Fixture):
    def test_unknown_concept_warns(self):
        self.write("learning/anchors.md", "## liskov\n- **Aliases**: lsp\n- **Hook**: h\n")
        r = self.check(quiz([q("mcq", concept="lsp"), q("recall", concept="ghost")]))
        self.assertTrue(r["ok"])
        self.assertEqual(["t-recall: concept 'ghost' is not an anchor or a concept in any topic"], r["warnings"])

    def test_map_file_is_not_a_quiz(self):
        self.write("quiz/concept-map.json", json.dumps({"confirmed": {"t-mcq": "x"}, "proposed": {}}))
        self.assertEqual({"ok": True, "errors": [], "warnings": []}, self.check(quiz([q("mcq")])))

    def test_every_result_has_warnings(self):
        self.assertEqual([], qc.validate_quiz(self.root, "quiz/topics/missing.json")["warnings"])


class CommandLine(Fixture):
    def run_cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = qc.main(["quiz_check.py", *args], root=self.root)
        return code, out.getvalue()

    def test_concepts_and_map(self):
        self.write("learning/anchors.md", "## t\n- **Hook**: h\n")
        self.write("quiz/topics/t.json", json.dumps(quiz([q("mcq", "t-mcq-01", source="t")])))
        self.assertEqual((0, {}), (lambda r: (r[0], json.loads(r[1])))(self.run_cli("concepts")))
        code, out = self.run_cli("map-concepts", "--propose")
        self.assertEqual((0, {"t-mcq-01": "t"}), (code, json.loads(out)["proposed"]))
        self.assertEqual((0, {"confirmed": 1}), (lambda r: (r[0], json.loads(r[1])))(self.run_cli("map-concepts", "--confirm")))

    def test_bad_usage_and_bad_map(self):
        self.assertEqual(2, self.run_cli("map-concepts")[0])
        self.assertEqual(2, self.run_cli()[0])
        self.write("quiz/concept-map.json", "{ broken")
        self.assertEqual((1, "quiz/concept-map.json is unreadable; fix it by hand\n"), self.run_cli("concepts"))


class ReviewFixes(Fixture):
    def test_quiz_id_must_be_a_slug(self):
        r = self.check(quiz([q("mcq")], id="Daily_2026"))
        self.assertIn("id must be lowercase letters, digits and hyphens", r["errors"])

    def test_quiz_id_used_by_another_file(self):
        self.write("quiz/topics/solid.json", json.dumps(quiz([q("recall", "other-1")], id="t-quiz")))
        r = self.check(quiz([q("mcq")]))
        self.assertIn("quiz id t-quiz already used by quiz/topics/solid.json", r["errors"])

    def test_predict_with_options_needs_code(self):
        bad = {"id": "t-predict", "format": "predict", "prompt": "p", "why": "w", "options": ["a", "b"], "answer": 0}
        r = self.check(quiz([bad]))
        self.assertFalse(r["ok"])
        self.assertIn("code", r["errors"][0])

    def test_bool_is_not_an_answer_index(self):
        self.assertFalse(self.check(quiz([q("mcq", answer=True)]))["ok"])
        self.assertFalse(self.check(quiz([q("multi", answers=[True])]))["ok"])
        self.assertFalse(self.check(quiz([q("bug", bugLines=[True])]))["ok"])

    def test_empty_cloze_alternative(self):
        r = self.check(quiz([q("cloze", text="run {{foo|}} now")]))
        self.assertFalse(r["ok"])
        self.assertIn("empty", r["errors"][0])

    def test_confidential_name_in_quiz_title_or_tags(self):
        for extra in ({"title": "acmecms stories"}, {"description": "about acme-pos"}, {"tags": ["acmecms"]}):
            with self.subTest(extra=extra):
                r = self.check(quiz([q("mcq")], **extra))
                self.assertTrue(any("names confidential" in e for e in r["errors"]), r)


if __name__ == "__main__":
    unittest.main()
