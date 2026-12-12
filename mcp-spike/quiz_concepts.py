#!/usr/bin/env python3
"""Joins Quiz Player answers to learning concepts, and works out each concept's rating.

A question belongs to a concept through its own `concept` field, or through a confirmed line in
`quiz/concept-map.json` for questions written before that field existed. Question files are never
edited. This module computes ratings; learning.py writes them to Progress.md.

Stdlib only. Command line: `quiz_check.py concepts` and `quiz_check.py map-concepts`.
"""

from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import health  # noqa: E402
import learning_anchors as la  # noqa: E402

MAP = "quiz/concept-map.json"
LAST = 6                 # answers that count towards a rating
SOLID_ANSWERS, SOLID_DAYS, SOLID, WEAK = 4, 2, 0.85, 0.60
RUBRIC_PASS = 0.7        # the same bar as the player
_NUMBERED = re.compile(r"^(.+?)-\d+$")


@dataclass(frozen=True)
class Graded:
    right: bool
    replay: bool
    sure_wrong: bool
    day: str             # local YYYY-MM-DD of the attempt


def rating(answers: list[Graded]) -> str | None:
    """solid, okay or shaky from the last 6 answers, oldest first. None when there are none."""
    recent = answers[-LAST:]
    if not recent:
        return None
    weights = [0.5 if a.right and a.replay else 1.0 for a in recent]
    share = sum(w for w, a in zip(weights, recent) if a.right) / sum(weights)
    if share < WEAK or any(a.sure_wrong for a in recent[-2:]):
        return "shaky"
    if (len(recent) >= SOLID_ANSWERS and len({a.day for a in recent}) >= SOLID_DAYS and share >= SOLID
            and not any(a.sure_wrong for a in recent[-3:])):
        return "solid"
    return "okay"


# ── reading ──────────────────────────────────────────────────────────────────────────────────

def _json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def questions(root: Path) -> dict[str, dict]:
    """Question id -> question, over every quiz file. A review copy is identical, so the first one will do."""
    out: dict[str, dict] = {}
    for path in sorted((root / "quiz").rglob("*.json")):
        if path.relative_to(root).as_posix().startswith("quiz/results/"):
            continue
        data = _json(path)
        for q in (data.get("questions") or []) if isinstance(data, dict) else []:
            if isinstance(q, dict) and isinstance(q.get("id"), str):
                out.setdefault(q["id"], q)
    return out


def load_map(root: Path) -> dict[str, dict[str, str]]:
    path = root / MAP
    if not path.is_file():
        return {"confirmed": {}, "proposed": {}}
    data = _json(path)
    if not isinstance(data, dict) or not all(isinstance(data.get(k, {}), dict) for k in ("confirmed", "proposed")):
        raise ValueError(f"{MAP} is unreadable; fix it by hand")
    return {"confirmed": data.get("confirmed", {}), "proposed": data.get("proposed", {})}


def _progress_concepts(root: Path) -> list[str]:
    out: list[str] = []
    for path in sorted((root / "learning").glob("[!_]*/Progress.md")):
        out += [row[0] for row in health.progress_rows(path.read_text(encoding="utf-8")) if la.norm(row[0])]
    return out


def concept_key(anchors: dict[str, la.Anchor], name: str) -> str:
    """One id per concept, whichever of its names was used."""
    return la.canonical(anchors, name) or la.slug(name)


def _names(root: Path) -> dict[str, str]:
    """norm(name) -> concept id, for every anchor id, alias and Progress concept."""
    anchors = la.load(root)
    out = {la.norm(c): concept_key(anchors, c) for c in _progress_concepts(root)}
    for id, a in anchors.items():
        out.update({la.norm(n): id for n in (id, *a.aliases)})
    return out


def known(root: Path) -> set[str]:
    return set(_names(root))


# ── ratings ──────────────────────────────────────────────────────────────────────────────────

def _grade(answer: dict, question: dict) -> bool | None:
    """Right, wrong, or None when the answer was never graded. Same rule as the player's countsCorrect."""
    if isinstance(answer.get("correct"), bool):
        return answer["correct"]
    if (question.get("format") or answer.get("format")) == "scenario":
        hits, rubric = answer.get("rubricHits"), question.get("rubric")
        return len(hits) / len(rubric) >= RUBRIC_PASS if isinstance(hits, list) and rubric else None
    return answer["selfGrade"] in ("good", "easy") if answer.get("selfGrade") else None


def _attempts(root: Path) -> list[tuple[datetime, dict]]:
    """Every readable attempt, oldest first. Finished or not, what was answered counts."""
    out = []
    for path in sorted((root / "quiz" / "results").rglob("*.json")):
        data = _json(path)
        if not isinstance(data, dict) or not isinstance(data.get("answers"), list):
            continue
        try:
            out.append((datetime.fromisoformat(str(data.get("startedAt")).replace("Z", "+00:00")).astimezone(), data))
        except ValueError:
            continue
    return sorted(out, key=lambda x: x[0])


def concepts(root: Path) -> dict[str, dict]:
    """Concept id -> {"right", "total", "sure_wrong", "last", "rating"} over its last 6 graded answers."""
    anchors = la.load(root)
    asked = questions(root)
    confirmed = load_map(root)["confirmed"]
    graded: dict[str, list[Graded]] = {}
    for started, data in _attempts(root):
        for answer in data["answers"]:
            if not isinstance(answer, dict) or not isinstance(answer.get("questionId"), str):
                continue
            question = asked.get(answer["questionId"], {})
            name = question.get("concept") or confirmed.get(answer["questionId"])
            right = _grade(answer, question)
            if right is None or not isinstance(name, str) or not la.norm(name):
                continue
            graded.setdefault(concept_key(anchors, name), []).append(
                Graded(right, data.get("mode") == "replay", not right and answer.get("confidence") == "sure",
                       started.date().isoformat()))
    return {c: {"right": sum(a.right for a in g[-LAST:]), "total": len(g[-LAST:]),
                "sure_wrong": sum(a.sure_wrong for a in g[-LAST:]), "last": g[-1].day, "rating": rating(g)}
            for c, g in sorted(graded.items())}


# ── the map for older questions ──────────────────────────────────────────────────────────────

def _parts(qid: str, question: dict) -> tuple[str, str]:
    """`{source}-{sub}-{NN}` -> (source, sub). The question's own source says where the split is."""
    m = _NUMBERED.match(qid)
    stem = m[1] if m else qid
    source = question.get("source") if isinstance(question.get("source"), str) else ""
    if source and stem == source:
        return source, ""
    return (source, stem[len(source) + 1:]) if source and stem.startswith(source + "-") else (source, stem)


def _write_map(root: Path, data: dict) -> None:
    path = root / MAP
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def propose(root: Path) -> dict:
    """Guess a concept for each older question by name. Exact names only; near ones are returned as aliases to offer."""
    stored = load_map(root)
    names = _names(root)
    proposed: dict[str, str] = {}
    near: dict[tuple[str, str], list[str]] = {}
    for qid, question in sorted(questions(root).items()):
        if question.get("concept") or qid in stored["confirmed"]:
            continue
        source, sub = _parts(qid, question)
        concept = names.get(la.norm(sub)) or names.get(la.norm(source))
        if concept:
            proposed[qid] = concept
            continue
        words = la.tokens(sub)
        for c in {c for n, c in names.items() if words and (words < la.tokens(n) or la.tokens(n) < words)}:
            near.setdefault((sub, c), []).append(qid)
    if (root / "quiz").is_dir():
        _write_map(root, {"confirmed": stored["confirmed"], "proposed": proposed})
    return {"proposed": proposed, "near": [{"sub": s, "concept": c, "questions": q} for (s, c), q in sorted(near.items())]}


def confirm(root: Path, skip=()) -> int:
    """Accept the proposals, except the concepts or question ids in skip."""
    stored = load_map(root)
    if unknown := [s for s in skip if s not in stored["proposed"] and s not in stored["proposed"].values()]:
        raise ValueError(f"nothing proposed is called {', '.join(unknown)}; nothing was confirmed")
    taken = {q: c for q, c in stored["proposed"].items() if q not in skip and c not in skip}
    if stored["proposed"]:
        _write_map(root, {"confirmed": {**taken, **stored["confirmed"]}, "proposed": {}})
    return len(taken)
