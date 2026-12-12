#!/usr/bin/env python3
"""quiz_check — validates quiz/v1 files for the Quiz Player.

Stdlib only, so it runs under any python3 (Claude Code, Codex).

    python3 mcp-spike/quiz_check.py validate quiz/topics/solid.json
    python3 mcp-spike/quiz_check.py concepts                     (score per learning concept; read-only)
    python3 mcp-spike/quiz_check.py map-concepts --propose       (match older questions to concepts)
    python3 mcp-spike/quiz_check.py map-concepts --confirm [--skip CONCEPT_OR_QUESTION ...]

validate prints {"ok": bool, "errors": [str], "warnings": [str]}; exit 0 when ok. A warning never fails it.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import publish_page  # noqa: E402  (shares the confidential list and frontmatter reader)

FORMATS = {"mcq", "multi", "pairs", "cloze", "wordbank", "recall", "parsons", "categorise", "predict", "bug", "scenario"}
BLANK = re.compile(r"\{\{([^}]+)\}\}")
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]*$")


def _int(x) -> bool:
    """An int that is not a bool (JSON true would pass isinstance(x, int))."""
    return type(x) is int


def _text_fields(q: dict) -> list[str]:
    out: list[str] = []
    for key in ("prompt", "why", "text", "modelAnswer", "code", "answerText"):
        if isinstance(q.get(key), str):
            out.append(q[key])
    for key in ("options", "distractors", "lines", "rubric", "groups"):
        if isinstance(q.get(key), list):
            out.extend(str(x) for x in q[key])
    for pair in q.get("pairs") or []:
        if isinstance(pair, list):
            out.extend(str(x) for x in pair)
    for item in q.get("items") or []:
        if isinstance(item, dict):
            out.append(str(item.get("text", "")))
    return out


def _format_errors(q: dict) -> str | None:
    """The first missing or invalid format-specific field, or None."""
    fmt = q["format"]
    if fmt in ("mcq", "multi") or (fmt == "predict" and "options" in q):
        opts = q.get("options")
        if not isinstance(opts, list) or len(opts) < 2:
            return "options needs at least 2 entries"
    if fmt in ("mcq",) or (fmt == "predict" and "options" in q):
        a = q.get("answer")
        if not _int(a) or not 0 <= a < len(q["options"]):
            return "answer must be an index into options"
    if fmt == "multi":
        a = q.get("answers")
        if not isinstance(a, list) or not a or any(not _int(i) or not 0 <= i < len(q["options"]) for i in a):
            return "answers must be indexes into options"
    if fmt == "pairs":
        p = q.get("pairs")
        if not isinstance(p, list) or len(p) < 2 or any(not isinstance(x, list) or len(x) != 2 for x in p):
            return "pairs needs at least 2 [left, right] pairs"
    if fmt in ("cloze", "wordbank"):
        if not isinstance(q.get("text"), str) or not BLANK.search(q["text"]):
            return "text needs at least one {{blank}}"
        if any(not alt.strip() for m in BLANK.finditer(q["text"]) for alt in m.group(1).split("|")):
            return "text has an empty {{blank}} alternative"
    if fmt == "wordbank" and not isinstance(q.get("distractors"), list):
        return "distractors must be a list (it may be empty)"
    if fmt == "recall" and not (isinstance(q.get("modelAnswer"), str) and q["modelAnswer"].strip()):
        return "modelAnswer is required"
    if fmt == "parsons":
        lines = q.get("lines")
        if not isinstance(lines, list) or len(lines) < 2:
            return "lines needs at least 2 lines in the correct order"
    if fmt == "categorise":
        groups = q.get("groups")
        items = q.get("items")
        if not isinstance(groups, list) or len(groups) < 2:
            return "groups needs at least 2 groups"
        if not isinstance(items, list) or not items or any(not isinstance(i, dict) or i.get("group") not in groups for i in items):
            return "items must each name one of the groups"
    if fmt == "predict" and not (isinstance(q.get("code"), str) and q["code"].strip()):
        return "predict needs code"
    if fmt == "predict" and "options" not in q:
        if not (isinstance(q.get("code"), str) and isinstance(q.get("answerText"), str) and q["answerText"].strip()):
            return "predict needs code and either options + answer or answerText"
    if fmt == "bug":
        code = q.get("code")
        n = len(code.split("\n")) if isinstance(code, str) else 0
        bl = q.get("bugLines")
        if not n or not isinstance(bl, list) or not bl or any(not _int(i) or not 1 <= i <= n for i in bl):
            return "bugLines must be 1-based line numbers within code"
    if fmt == "scenario":
        r = q.get("rubric")
        if not isinstance(r, list) or not r:
            return "rubric needs at least one point"
    return None


def _note_is_confidential(root: Path, slug: str) -> bool:
    for folder in ("knowledge", "journal"):
        for path in (root / folder).rglob(f"{slug}.md") if (root / folder).is_dir() else []:
            meta, _ = publish_page.split_frontmatter(path.read_text(errors="replace"))
            tags = (meta or {}).get("tags") or []
            if isinstance(tags, str):
                tags = [tags]
            if "confidential" in [str(t) for t in tags]:
                return True
    return False


def _quiz_ids_elsewhere(root: Path, rel: str) -> dict[str, str]:
    """Quiz id -> file for every other quiz file (results excluded): results are filed by quiz id."""
    seen: dict[str, str] = {}
    base = root / "quiz"
    for path in sorted(base.rglob("*.json")) if base.is_dir() else []:
        r = path.relative_to(root).as_posix()
        if r == rel or r.startswith("quiz/results/"):
            continue
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and isinstance(data.get("id"), str):
            seen.setdefault(data["id"], r)
    return seen


def _ids_elsewhere(root: Path, rel: str) -> dict[str, tuple[str, str]]:
    """Question id -> (file, canonical JSON) for every quiz file except this one and results."""
    seen: dict[str, tuple[str, str]] = {}
    base = root / "quiz"
    if not base.is_dir():
        return seen
    for path in sorted(base.rglob("*.json")):
        r = path.relative_to(root).as_posix()
        if r == rel or r.startswith("quiz/results/"):
            continue
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        for q in data.get("questions") or [] if isinstance(data, dict) else []:
            if isinstance(q, dict) and isinstance(q.get("id"), str):
                seen.setdefault(q["id"], (r, json.dumps(q, sort_keys=True)))
    return seen


def validate_quiz(root: Path, rel: str) -> dict:
    path = root / rel
    try:
        data = json.loads(path.read_text())
    except OSError:
        return {"ok": False, "errors": [f"{rel} not found"], "warnings": []}
    except ValueError as e:
        return {"ok": False, "errors": [f"unreadable JSON: {e}"], "warnings": []}
    errors: list[str] = []
    if not isinstance(data, dict):
        return {"ok": False, "errors": ["a quiz file is a JSON object"], "warnings": []}
    if data.get("schema") != "quiz/v1":
        errors.append("schema must be quiz/v1")
    for key in ("id", "title"):
        if not (isinstance(data.get(key), str) and data[key].strip()):
            errors.append(f"{key} is required")
    if isinstance(data.get("id"), str) and data["id"].strip():
        if not SLUG.match(data["id"]):
            errors.append("id must be lowercase letters, digits and hyphens")
        elif data["id"] in (other := _quiz_ids_elsewhere(root, rel)):
            errors.append(f"quiz id {data['id']} already used by {other[data['id']]}")
    questions = data.get("questions")
    if not isinstance(questions, list) or not questions:
        errors.append("questions must be a non-empty list")
        questions = []

    conf = publish_page.load_confidential(root)
    if conf is None:
        errors.append("confidential list missing")
    tagged = "confidential" in [str(t) for t in (data.get("tags") or [])]
    slugs = (conf or {}).get("projects", []) + (conf or {}).get("ecosystems", [])
    others = _ids_elsewhere(root, rel)
    seen: set[str] = set()

    if not tagged:
        quiz_text = "\n".join(str(x) for x in [data.get("title", ""), data.get("description", ""), *(data.get("tags") or [])])
        for slug in slugs:
            if re.search(rf"(?<![\w-]){re.escape(slug)}(?![\w-])", quiz_text, re.I):
                errors.append(f"quiz names confidential {slug}")
                break

    for i, q in enumerate(questions):
        if not isinstance(q, dict) or not isinstance(q.get("id"), str) or not q["id"].strip():
            errors.append(f"question {i + 1} needs an id")
            continue
        qid = q["id"]
        if qid in seen:
            errors.append(f"duplicate question id {qid}")
        seen.add(qid)
        # A review copy keeps its id and is word-for-word identical; anything else is a clash.
        if qid in others and others[qid][1] != json.dumps(q, sort_keys=True):
            errors.append(f"question id {qid} already used in {others[qid][0]} with different content")
        if q.get("format") not in FORMATS:
            errors.append(f"{qid}: unknown format {q.get('format')!r}")
            continue
        for key in ("prompt", "why"):
            if not (isinstance(q.get(key), str) and q[key].strip()):
                errors.append(f"{qid}: {key} is required")
        problem = _format_errors(q)
        if problem:
            errors.append(f"{qid}: {problem}")
        if not tagged:
            text = "\n".join(_text_fields(q) + [str(t) for t in (q.get("tags") or [])] + [str(q.get("source") or "")])
            for slug in slugs:
                if re.search(rf"(?<![\w-]){re.escape(slug)}(?![\w-])", text, re.I):
                    errors.append(f"{qid} names confidential {slug}")
                    break
            src = q.get("source")
            if isinstance(src, str) and src and _note_is_confidential(root, src):
                errors.append(f"{qid} cites confidential note {src}; tag the quiz confidential")
    return {"ok": not errors, "errors": errors, "warnings": _unknown_concepts(root, questions)}


def _unknown_concepts(root: Path, questions: list) -> list[str]:
    """A concept nobody knows would never reach a rating, so say so; it is not a broken quiz."""
    named = [(q.get("id"), q["concept"]) for q in questions if isinstance(q, dict) and q.get("concept")]
    if not named:
        return []
    import learning_anchors
    import quiz_concepts
    known = quiz_concepts.known(root)
    return [f"{qid}: concept {c!r} is not an anchor or a concept in any topic" for qid, c in named
            if learning_anchors.norm(str(c)) not in known]


def main(argv: list[str], root: Path | None = None) -> int:
    root = root or Path(__file__).resolve().parents[1]
    args = argv[1:]
    if len(args) == 2 and args[0] == "validate":
        result = validate_quiz(root, args[1])
        print(json.dumps(result))
        return 0 if result["ok"] else 1
    mapping = args[:1] == ["map-concepts"]
    confirm = mapping and args[1:2] == ["--confirm"] and (len(args) == 2 or (args[2] == "--skip" and len(args) > 3))
    if args != ["concepts"] and args != ["map-concepts", "--propose"] and not confirm:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    import quiz_concepts
    try:
        result = ({"confirmed": quiz_concepts.confirm(root, skip=args[3:])} if confirm
                  else quiz_concepts.propose(root) if mapping else quiz_concepts.concepts(root))
    except ValueError as e:
        print(e, file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
