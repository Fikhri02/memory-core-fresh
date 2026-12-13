"""Tests for mcp-spike/quiz_concepts.py — quiz answers become concept ratings. Stdlib only."""

import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mcp-spike"))

import learning_anchors as la  # noqa: E402
import quiz_concepts as qn  # noqa: E402


def G(right, day=1, sure=False, replay=False):
    return qn.Graded(right=right, replay=replay, sure_wrong=sure and not right, day=f"2027-01-{day:02d}")


def R(day=1):
    return G(True, day)


def W(day=1, sure=False):
    return G(False, day, sure)


class Rating(unittest.TestCase):
    def test_thresholds(self):
        for expected, answers in [
            (None, []),
            ("okay", [R(1)]),                                   # right, but too few for solid
            ("shaky", [W(1)]),
            ("solid", [R(1), R(1), R(2), R(2)]),
            ("okay", [R(1), R(1), R(1), R(1)]),                 # one day only
            ("okay", [W(1), R(1), R(2), R(2), R(3), R(3)]),     # 83%
            ("okay", [W(1), W(1), R(1), R(2), R(2)]),           # exactly 60%
            ("shaky", [W(1), W(1), W(1), R(1), R(2), R(2)]),    # 50%
            ("solid", [W(1)] + [R(2)] * 3 + [R(3)] * 3),        # the miss is outside the last 6
        ]:
            with self.subTest(expected=expected, n=len(answers)):
                self.assertEqual(expected, qn.rating(answers))

    def test_recent_confident_miss(self):
        self.assertEqual("shaky", qn.rating([R(1), R(1), R(2), R(2), W(3, sure=True), R(3)]))
        self.assertEqual("okay", qn.rating([R(1), R(1), R(2), W(2, sure=True), R(3), R(3)]))
        self.assertEqual("okay", qn.rating([R(1), R(1), R(2), R(2), W(3), R(3)]))

    def test_right_replays_weigh_half_on_both_sides(self):
        replay = G(True, 1, replay=True)
        self.assertEqual("okay", qn.rating([replay]))                      # not 50%
        self.assertEqual("shaky", qn.rating([W(1), replay]))               # 0.5 of 1.5
        self.assertEqual("okay", qn.rating([W(1), replay, R(1), R(1)]))    # 2.5 of 3.5


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.n = 0

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, data):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")

    def quiz(self, name, *questions):
        self.write(f"quiz/topics/{name}.json", {"schema": "quiz/v1", "id": name, "title": name, "questions": list(questions)})

    def attempt(self, *answers, mode="full", at=None, **extra):
        self.n += 1
        at = at or f"2027-01-{self.n:02d}T04:00:00.123Z"
        self.write(f"quiz/results/q/{self.n}.json", {
            "schema": "quiz-result/v1", "quizId": "q", "quizFile": "quiz/topics/q.json", "mode": mode,
            "startedAt": at, "finishedAt": None, "answers": list(answers), **extra})

    def concept(self, *names):
        for name in names:
            la.add(self.root, name, f"hook for {name}", "w", "e", "here", distinct=True)


def q(qid, concept=None, fmt="mcq", source=None, **over):
    d = {"id": qid, "format": fmt, "prompt": "p", "why": "w", **over}
    if concept:
        d["concept"] = concept
    if source:
        d["source"] = source
    return d


def ans(qid, correct=True, fmt="mcq", **over):
    return {"questionId": qid, "format": fmt, "correct": correct, **over}


class Join(Fixture):
    def test_concept_field_and_map_both_join(self):
        self.concept("liskov")
        self.quiz("q", q("a-01", "liskov"), q("solid-liskov-02", source="solid"), q("other-03"))
        self.write("quiz/concept-map.json", {"confirmed": {"solid-liskov-02": "liskov"}, "proposed": {}})
        self.attempt(ans("a-01"), ans("solid-liskov-02", False), ans("other-03"))
        got = qn.concepts(self.root)
        self.assertEqual(["liskov"], list(got))
        self.assertEqual((1, 2, 0, "shaky"), tuple(got["liskov"][k] for k in ("right", "total", "sure_wrong", "rating")))

    def test_alias_folds_into_one_concept(self):
        self.concept("liskov")
        la.alias(self.root, "liskov", "lsp")
        self.quiz("q", q("a-01", "lsp"), q("a-02", "liskov"))
        self.attempt(ans("a-01"), ans("a-02"))
        self.assertEqual({"liskov": 2}, {k: v["total"] for k, v in qn.concepts(self.root).items()})

    def test_auto_attempt_skips_do_not_count(self):
        self.quiz("q", *[q(f"a-{i:02d}", "x") for i in range(9)])
        self.attempt(ans("a-00"), mode="auto", questionIds=[f"a-{i:02d}" for i in range(9)])
        self.assertEqual(1, qn.concepts(self.root)["x"]["total"])

    def test_unfinished_attempt_counts_only_answers(self):
        self.quiz("q", q("a-01", "x"), q("a-02", "x"), q("a-03", "x"))
        self.attempt(ans("a-01"), ans("a-02"), {"questionId": "a-03", "format": "recall", "correct": None})
        self.assertEqual(2, qn.concepts(self.root)["x"]["total"])

    def test_scenario_needs_seventy_percent(self):
        rubric = ["1", "2", "3", "4"]
        for hits, right in (([0, 1, 2], 1), ([0, 1], 0), ([], 0)):
            with self.subTest(hits=hits), tempfile.TemporaryDirectory() as tmp:
                self.root = Path(tmp)
                self.quiz("q", q("s-01", "x", "scenario", rubric=rubric))
                self.attempt(ans("s-01", None, "scenario", rubricHits=hits))
                got = qn.concepts(self.root)["x"]
                self.assertEqual((right, 1), (got["right"], got["total"]))

    def test_hard_is_wrong_good_is_right(self):
        self.quiz("q", q("r-01", "x", "recall"))
        for grade in ("again", "hard", "good", "easy"):
            self.attempt(ans("r-01", None, "recall", selfGrade=grade))
        self.assertEqual((2, 4), tuple(qn.concepts(self.root)["x"][k] for k in ("right", "total")))

    def test_confident_miss_is_counted(self):
        self.quiz("q", q("a-01", "x"))
        self.attempt(ans("a-01", False, confidence="sure"))
        self.attempt(ans("a-01", False, confidence="guess"))
        self.assertEqual(1, qn.concepts(self.root)["x"]["sure_wrong"])

    def test_only_the_last_six_by_start_time(self):
        self.quiz("q", q("a-01", "x"))
        self.attempt(ans("a-01", False), at="2027-02-01T04:00:00.000Z")      # written first, happened last
        for day in range(1, 8):
            self.attempt(ans("a-01"), at=f"2027-01-{day:02d}T04:00:00.000Z")
        got = qn.concepts(self.root)["x"]
        self.assertEqual((5, 6, "2027-02-01"), (got["right"], got["total"], got["last"]))

    def test_days_are_local(self):
        self.quiz("q", q("a-01", "x"))
        self.attempt(ans("a-01"), at="2027-01-04T15:30:00.000Z")
        self.attempt(ans("a-01"), at="2027-01-04T16:30:00.000Z")
        before = os.environ.get("TZ")
        try:
            os.environ["TZ"] = "Asia/Kuala_Lumpur"
            time.tzset()
            self.assertEqual("2027-01-05", qn.concepts(self.root)["x"]["last"])
        finally:
            os.environ.pop("TZ") if before is None else os.environ.update(TZ=before)
            time.tzset()

    def test_unreadable_results_are_skipped(self):
        self.quiz("q", q("a-01", "x"))
        self.write("quiz/results/q/bad.json", "{ not json")
        self.write("quiz/results/q/list.json", [])
        self.write("quiz/results/q/nodate.json", {"answers": [ans("a-01")]})
        self.attempt(ans("a-01"), "junk", {"questionId": 4})
        self.assertEqual(1, qn.concepts(self.root)["x"]["total"])

    def test_nothing_there(self):
        self.assertEqual({}, qn.concepts(self.root))


class Map(Fixture):
    def setUp(self):
        super().setUp()
        self.concept("liskov", "strangler-fig", "outbox-pattern")
        la.alias(self.root, "liskov", "lsp")
        self.quiz("q", q("solid-lsp-01", source="solid"), q("solid-lsp-isp-01", source="solid"),
                  q("strangler-fig-scenario-01", source="strangler-fig"),
                  q("distributed-outbox-02", source="distributed"), q("solid-lsp-09", "liskov", source="solid"))

    def stored(self):
        return json.loads((self.root / "quiz/concept-map.json").read_text())

    def test_proposal_is_exact(self):
        self.assertEqual({"solid-lsp-01": "liskov", "strangler-fig-scenario-01": "strangler-fig"},
                         qn.propose(self.root)["proposed"])

    def test_near_miss_is_suggested_not_mapped(self):
        got = qn.propose(self.root)
        self.assertEqual([{"sub": "outbox", "concept": "outbox-pattern", "questions": ["distributed-outbox-02"]}],
                         [n for n in got["near"] if n["concept"] == "outbox-pattern"])
        self.assertNotIn("distributed-outbox-02", got["proposed"])

    def test_progress_concepts_are_known_too(self):
        self.write("learning/backend/Progress.md",
                   "| Concept | Module | Confidence | Last reviewed | Note |\n|---|---|---|---|---|\n| outbox | off-plan | — | — | — |\n")
        self.assertEqual("outbox", qn.propose(self.root)["proposed"]["distributed-outbox-02"])

    def test_unconfirmed_map_never_rates(self):
        self.attempt(ans("solid-lsp-01"))
        qn.propose(self.root)
        self.assertEqual({}, qn.concepts(self.root))
        self.assertEqual(2, qn.confirm(self.root))
        self.assertEqual(1, qn.concepts(self.root)["liskov"]["total"])

    def test_confirm_can_skip(self):
        qn.propose(self.root)
        self.assertEqual(1, qn.confirm(self.root, skip=["strangler-fig"]))
        self.assertEqual({"confirmed": {"solid-lsp-01": "liskov"}, "proposed": {}}, self.stored())

    def test_a_skip_that_matches_nothing_is_refused(self):
        qn.propose(self.root)
        with self.assertRaisesRegex(ValueError, "strangler figs"):
            qn.confirm(self.root, skip=["strangler figs"])
        self.assertEqual(2, len(self.stored()["proposed"]))

    def test_rerun_keeps_confirmed(self):
        qn.propose(self.root)
        qn.confirm(self.root)
        before = self.stored()["confirmed"]
        la.alias(self.root, "outbox-pattern", "outbox")
        self.assertEqual({"distributed-outbox-02": "outbox-pattern"}, qn.propose(self.root)["proposed"])
        self.assertEqual(before, self.stored()["confirmed"])

    def test_unreadable_map_is_never_overwritten(self):
        self.write("quiz/concept-map.json", "{ broken")
        with self.assertRaises(ValueError):
            qn.propose(self.root)
        self.assertEqual("{ broken", (self.root / "quiz/concept-map.json").read_text())


if __name__ == "__main__":
    unittest.main()
