#!/usr/bin/env python3
"""Learning topics: the brief every session starts with, ratings from quiz answers, and the ChatGPT log.

    python3 mcp-spike/learning.py brief TOPIC                    six lines on where the topic stands (read-only)
    python3 mcp-spike/learning.py rate --topic TOPIC [--apply]   ratings from the Quiz Player; prints what changed
    python3 mcp-spike/learning.py anchor get TERM [TERM ...]     one JSON line per term
    python3 mcp-spike/learning.py anchor add ID --hook H --wording W --example E --from F
                                             [--alias NAME ...] [--replace] [--distinct]
    python3 mcp-spike/learning.py anchor freeze ID TERM [--ref LABEL] [--wording W]
    python3 mcp-spike/learning.py anchor alias ID NAME
    python3 mcp-spike/learning.py anchor seen ID TEXT
    python3 mcp-spike/learning.py chatgpt state
    python3 mcp-spike/learning.py chatgpt mark --id ID --title T --last TIME --topic TOPIC
    python3 mcp-spike/learning.py chatgpt listed --at TIME [--projects-at TIME]

Stdlib only. A problem is one line on stderr and exit 1.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import health  # noqa: E402
import learning_anchors as la  # noqa: E402
import quiz_concepts as qn  # noqa: E402

CHAT_LOG = "learning/chatgpt-log.md"
CHAT_TEMPLATE = "learning/_template/chatgpt-log.md"
CHAT_HEADER = "| Chat | Title | Last message logged | Topic |"
CHAT_STALE_DAYS = 7
MAX_CONCEPTS = 4
MAX_WEAK = 3
MAX_RAW = 100
NONE = {"", "—", "–", "-"}

_COMMENT = re.compile(r"<!--.*?-->", re.S)
_MODULE = re.compile(r"^## (M\d+)\s*(?:[—–-]\s*)?(.*?)\s*$")
_TASK = re.compile(r"^- \[([ xX])\] (.+?)\s*$")
_JOB = re.compile(r"^J\d+\b")
_DAY = re.compile(r"^### (\d{4}-\d{2}-\d{2})\b")
_LINE = re.compile(r"^- (\d{4}-\d{2}-\d{2}) · ([^·]+?) · (.+?)(?: — .*)?$")
_HERE = re.compile(r"^\[here\]\s+(\w+)\s+—\s+(.*)$", re.I)
_CHAT = re.compile(r'^\[ChatGPT\]\s+"(.*)"\s+\([^()]*\)\s+—\s+(.*)$', re.I)
_PACE = re.compile(r"(\d+)\s+weeks?\s+from\s+(\d{4}-\d{2}-\d{2})")
_LISTED = re.compile(r"^\*\*Last listed\*\*:[ \t]*(.*?)[ \t]*$", re.M)
_PROJECTS = re.compile(r"^\*\*Projects last listed\*\*:[ \t]*(.*?)[ \t]*$", re.M)
_NOTE = re.compile(r"^Notes/[^/\\]+\.md$")


# ── files ────────────────────────────────────────────────────────────────────────────────────

def _text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _topics(root: Path) -> list[str]:
    return sorted(p.parent.name for p in (root / "learning").glob("[!_]*/Progress.md"))


def _topic(root: Path, slug: str) -> Path:
    if slug not in _topics(root):
        raise ValueError(f"no topic called '{slug}'; topics: {', '.join(_topics(root)) or 'none yet'}")
    return root / "learning" / slug


def _date(text: str) -> date | None:
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _day(d: date, today: date) -> str:
    """5 Jan, with the year only when it is far enough away to matter."""
    return f"{d.day} {d:%b}" + (f" {d.year}" if abs((today - d).days) > 300 else "")


# ── a topic's files ──────────────────────────────────────────────────────────────────────────

@dataclass
class Module:
    id: str
    name: str
    closed: bool
    left: list[str] = field(default_factory=list)
    total: int = 0


@dataclass
class Plan:
    modules: list[Module]
    job: list[tuple[bool, str]]
    extras: list[tuple[date, str, str]]     # off-plan or covered: (day, where, concept)


def _field(text: str, name: str) -> str:
    m = re.search(rf"^\*\*{re.escape(name)}\*\*:[ \t]*(.*?)[ \t]*$", text, re.M)
    return m[1] if m else ""


def _plan(text: str) -> Plan:
    plan = Plan([], [], [])
    section = ""
    for line in _COMMENT.sub("", text).splitlines():
        if line.startswith("## "):
            section = la.norm(line[3:])
            if m := _MODULE.match(line):
                section = "module"
                plan.modules.append(Module(m[1], m[2].rstrip("✓ ").strip(), m[2].endswith("✓")))
        elif m := _TASK.match(line):
            done, what = m[1] != " ", m[2]
            if section == "on the job" and _JOB.match(what):
                plan.job.append((done, what))
            elif section == "module":
                plan.modules[-1].total += 1
                if not done:
                    plan.modules[-1].left.append(what)
        elif section in ("off plan", "covered") and (m := _LINE.match(line)) and (d := _date(m[1])):
            plan.extras.append((d, m[2].strip(), m[3].strip()))
    return plan


def _sessions(progress: str) -> tuple[list[tuple[date, str]], int]:
    """(log bullets, oldest first; how many have no readable day). Days may be filed out of order;
    inside a day the file's order holds."""
    out: list[tuple[date, str]] = []
    undated = 0
    day: date | None = None
    inside = False
    for line in _COMMENT.sub("", progress).splitlines():
        if line.startswith("## "):
            inside, day = la.norm(line[3:]) == "log", None
        elif line.startswith("### "):
            m = _DAY.match(line)
            day = _date(m[1]) if m else None
        elif inside and line.startswith(("- ", "* ")):
            if day:
                out.append((day, line[2:].strip()))
            else:
                undated += 1
    return sorted(out, key=lambda s: s[0]), undated


def _short(names: str) -> str:
    items = [n.strip() for n in names.split(",") if n.strip()]
    more = len(items) - MAX_CONCEPTS
    return ", ".join(items[:MAX_CONCEPTS]) + (f", +{more} more" if more > 0 else "")


def _what(rest: str) -> str:
    """`covered: a, b · ticked: M1.1 · off-plan: c` as one readable phrase. A revision lists its concepts bare."""
    pieces = rest.split(" · ")
    parts = {k.strip().lower(): v for k, v in (p.split(":", 1) for p in pieces if ":" in p)}
    if not parts:
        return _short(rest)
    bare = pieces[0] if ":" not in pieces[0] else ""
    said = [_short(parts.get("covered") or bare)] if parts.get("covered") or bare else []
    if parts.get("ticked"):
        said.append(f"ticked {parts['ticked'].strip()}")
    if parts.get("off-plan") and not parts.get("covered"):
        said.append(f"off-plan {_short(parts['off-plan'])}")
    return ", ".join(said) or _short(rest)


def _session_line(session: tuple[date, str], today: date) -> str:
    day, bullet = _day(session[0], today), session[1]
    if m := _CHAT.match(bullet):
        return f'{day}, ChatGPT, "{m[1]}" — {_what(m[2])}'
    if m := _HERE.match(bullet):
        return f"{day}, here, {m[1].lower()} — {_what(m[2])}"
    return f"{day}, {bullet[:MAX_RAW]}" + ("…" if len(bullet) > MAX_RAW else "")


# ── the brief ────────────────────────────────────────────────────────────────────────────────

def _week(pace: str, today: date) -> str:
    m = _PACE.search(pace)
    start = _date(m[2]) if m else None
    if not start:
        return ""
    weeks = int(m[1])
    end = start + timedelta(weeks=weeks, days=-1)
    if today < start:
        return f"starts {_day(start, today)}"
    if today > end:
        return f"planned {weeks} weeks ended {_day(end, today)}"
    return f"week {(today - start).days // 7 + 1} of {weeks}"


def brief(root: Path, topic: str, today: date) -> list[str]:
    folder = _topic(root, topic)
    general, progress = _COMMENT.sub("", _text(folder / "General.md")), _text(folder / "Progress.md")
    plan = _plan(_text(folder / "Study-Plan.md"))
    heading = re.search(r"^# (.+?)\s*$", general, re.M)
    title = heading[1] if heading else topic
    is_open = _field(general, "Source").lower().startswith("open")
    current = next((m for m in plan.modules if not m.closed), None)

    if is_open:
        n = len({la.norm(c) for _, _, c in plan.extras})
        first = [title, "open topic", f"{n} concept{'' if n == 1 else 's'} covered"]
    elif current:
        first = [title, _week(_field(general, "Pace"), today), f"{current.id} {current.name}".strip(),
                 f"{len(current.left)} of {current.total} objective{'' if current.total == 1 else 's'} left"]
    else:
        first = [title, _week(_field(general, "Pace"), today), "every module is closed" if plan.modules else "no modules yet"]

    sessions, undated = _sessions(progress)
    last = [_session_line(s, today) for s in reversed(sessions[-2:])] + ["nothing yet"] * 2

    label = "Covered" if is_open else "Off-plan"
    extras = "none"
    if plan.extras:
        day, where, concept = sorted(plan.extras, key=lambda e: e[0])[-1]
        extras = f"{len(plan.extras)} (latest {concept}, {_day(day, today)}, {where})"

    anchors = la.load(root)
    mine = {qn.concept_key(anchors, row[0]) for row in health.progress_rows(progress)}
    tested = {c: s for c, s in qn.concepts(root).items() if c in mine}
    weak = sorted((c for c, s in tested.items() if s["rating"] == "shaky"),
                  key=lambda c: (tested[c]["right"] / tested[c]["total"], -tested[c]["sure_wrong"], c))
    if weak:
        shown = " · ".join(f"{c} {tested[c]['right']}/{tested[c]['total']}"
                           + (f", {tested[c]['sure_wrong']} sure-but-wrong" if tested[c]["sure_wrong"] else "")
                           for c in weak[:MAX_WEAK])
        shown += f" · +{len(weak) - MAX_WEAK} more" if len(weak) > MAX_WEAK else ""
    else:
        shown = f"none of {len(tested)} tested" if tested else "none tested yet"

    objective = next((o for m in plan.modules if not m.closed for o in m.left), None)
    if is_open:
        coming = f"{weak[0]} (weakest)" if weak else "nothing planned"
    elif objective:
        coming = objective
    elif current:
        coming = f"close {current.id}, nothing is left in it"
    else:
        coming = "every module is closed" if plan.modules else "nothing planned"

    lines = [" · ".join(p for p in first if p), f"Last: {last[0]}", f"Before: {last[1]}", f"{label} so far: {extras}",
             f"Weak (Quiz Player): {shown}", f"Next up: {coming}"]

    starts = _date(_field(general, "On the job from"))
    if plan.job and starts and today >= starts:
        done = sum(d for d, _ in plan.job)
        following = next((what for d, what in plan.job if not d), None)
        lines.append(f"On the job: {done} of {len(plan.job)}" + (f" · next {following}" if following else ""))

    warnings = []
    since = chatgpt_state(root)["since"]
    if since and (days := (today - _moment(since).astimezone().date()).days) >= CHAT_STALE_DAYS:
        warnings.append(f"ChatGPT last logged {days} days ago")
    if undated:
        warnings.append(f"{undated} log entr{'y has' if undated == 1 else 'ies have'} no readable date")
    if (status := _field(general, "Status").lower()) in ("paused", "done"):
        warnings.append(f"topic {status}")
    return lines + ([" · ".join(warnings)] if warnings else [])


# ── ratings ──────────────────────────────────────────────────────────────────────────────────

def _stub_note(root: Path, topic: str, concept: str, module: str, anchor: la.Anchor | None) -> str:
    """The note template with what is known filled in; its other prompts are dropped."""
    template = _text(root / "learning/_template/note.md") or (
        "# {concept-id}\n\n**Topic**: {topic} · **Module**: M{n}\n\n## In one line\n\n## Anchor\n\nsee learning/anchors.md § {concept-id}\n")
    text = template.replace("**Module**: M{n}", f"**Module**: {module}").replace("{topic}", topic)
    text = text.replace("learning/anchors.md § {concept-id}", f"learning/anchors.md § {anchor.id if anchor else concept}")
    text = text.replace("{concept-id}", concept)
    text = text.replace("## In one line\n", f"## In one line\n\n{(anchor.wording if anchor else '') or '(not written yet)'}\n", 1)
    return "\n".join(l for l in text.splitlines() if not re.search(r"\{[^}]*\}", l)) + "\n"


def _note_for(folder: Path, concept: str, cell: str) -> tuple[str, str | None]:
    """(what the Note cell should say, the note to create or None). Whatever the user put there is kept:
    only an empty cell is filled in, and only the standard place is ever created."""
    path, standard = health._note_path(cell), f"Notes/{la.slug(concept)}.md"
    if path in NONE:
        return standard, None if (folder / standard).is_file() else standard
    return cell, path if _NOTE.match(path) and not (folder / path).is_file() else None


def rate(root: Path, topic: str, apply: bool) -> list[dict]:
    """Ratings for this topic's concepts from quiz answers, written to every topic that lists them.
    Returns the ratings that change, and the notes made for them. Concepts with no graded answer keep what they have."""
    _topic(root, topic)
    anchors = la.load(root)
    tested = qn.concepts(root)
    texts = {t: _text(root / "learning" / t / "Progress.md") for t in _topics(root)}
    rows = {t: [(qn.concept_key(anchors, r[0]), r) for r in health.progress_rows(text)] for t, text in texts.items()}
    changes: dict[str, dict] = {}
    for key in dict.fromkeys(k for k, _ in rows[topic]):
        score = tested.get(key)
        if not score:
            continue
        for t in [topic, *(x for x in rows if x != topic)]:
            for k, (concept, module, old, reviewed, cell) in rows[t]:
                if k != key:
                    continue
                folder = root / "learning" / t
                noted, missing = _note_for(folder, concept, cell)
                changed = health._rating(old) != score["rating"]
                if changed:
                    change = changes.setdefault(key, {"concept": key, "from": old, "to": score["rating"], "right": score["right"],
                                                      "total": score["total"], "topics": [], "notes": []})
                    change["topics"].append(t)
                    if missing:
                        change["notes"].append(f"learning/{t}/{missing}")
                if apply and missing:
                    _write(folder / missing, _stub_note(root, t, concept, module, anchors.get(key)))
                if apply and (changed or reviewed != score["last"] or noted != cell):
                    before = next(l for l in texts[t].splitlines() if health.progress_rows(l) == [(concept, module, old, reviewed, cell)])
                    after = f"| {concept} | {module} | {score['rating']} | {score['last']} | {noted} |"
                    texts[t] = texts[t].replace(before, after, 1)
                    _write(folder / "Progress.md", texts[t])
    return list(changes.values())


# ── the ChatGPT log ──────────────────────────────────────────────────────────────────────────

def _moment(text: str) -> datetime:
    """An ISO time that says which zone it is in."""
    try:
        at = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"'{text}' is not a time like 2027-01-05T10:00:00Z") from None
    if at.tzinfo is None:
        raise ValueError(f"'{text}' needs a time zone, like 2027-01-05T10:00:00Z")
    return at


def _utc(text: str) -> str:
    return _moment(text).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _readable(text: str) -> str | None:
    """The time in UTC, or None for a blank or a hand edit that isn't a time with a zone."""
    try:
        return _utc(text)
    except ValueError:
        return None


def _chat_rows(text: str) -> list[list[str]]:
    rows = [[c.strip() for c in l.strip().strip("|").split("|")] for l in text.splitlines() if l.startswith("|")]
    return [r for r in rows if len(r) == 4 and r[0] != "Chat" and not health.SEPARATOR_CELL.match(r[0])]


def chatgpt_state(root: Path) -> dict:
    """What the page needs to list only new chats: when chats, and chats inside Projects, were last listed, and how
    far each chat was read. A time nobody can read counts as none, so its chat is offered again."""
    text = _text(root / CHAT_LOG)
    since, projects = (_readable(m[1]) if (m := line.search(text)) else None for line in (_LISTED, _PROJECTS))
    return {"since": since, "projects_since": projects,
            "marks": {r[0]: last for r in _chat_rows(text) if (last := _readable(r[2]))}}


def _chat_log(root: Path) -> str:
    return _text(root / CHAT_LOG) or _text(root / CHAT_TEMPLATE) or (
        f"# ChatGPT log\n\n**Last listed**: —\n**Projects last listed**: —\n\n{CHAT_HEADER}\n|------|-------|---------------------|-------|\n")


def _cell(text: str) -> str:
    return " ".join(text.replace("|", "/").split()) or "—"


def chatgpt_mark(root: Path, id: str, title: str, last: str, topic: str) -> None:
    """Record that a chat was read up to its message at `last`."""
    row = f"| {_cell(id)} | {_cell(title)} | {_utc(last)} | {_cell(topic)} |"
    lines = _chat_log(root).splitlines()
    for i, line in enumerate(lines):
        if line.startswith("|") and [c.strip() for c in line.strip().strip("|").split("|")][0] == _cell(id):
            lines[i] = row
            break
    else:
        table = [i for i, l in enumerate(lines) if l.startswith("|")]
        if not table:
            raise ValueError(f"{CHAT_LOG} has no table; its header is {CHAT_HEADER}")
        lines.insert(table[-1] + 1, row)
    _write(root / CHAT_LOG, "\n".join(lines) + "\n")


def chatgpt_listed(root: Path, at: str, projects_at: str | None = None) -> None:
    """Every chat up to this time has been filed or set aside. Chats inside Projects have their own time, which stands
    still while they can't be listed. Neither moves back."""
    state, text = chatgpt_state(root), _chat_log(root)
    if not _LISTED.search(text):
        raise ValueError(f"{CHAT_LOG} has no '**Last listed**:' line")
    # UTC times in one format, so the later one also sorts later.
    since = max(_utc(at), state["since"] or "")
    projects = max(_utc(projects_at) if projects_at else "", state["projects_since"] or "") or "—"
    text = re.sub(r"^\*\*Projects last listed\*\*:.*\n?", "", text, flags=re.M)
    text = _LISTED.sub(f"**Last listed**: {since}\n**Projects last listed**: {projects}", text, count=1)
    if text != _text(root / CHAT_LOG):
        _write(root / CHAT_LOG, text)


# ── command line ─────────────────────────────────────────────────────────────────────────────

def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="learning.py", usage="learning.py [--root DIR] COMMAND …",
                                description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("brief").add_argument("topic")
    r = sub.add_parser("rate")
    r.add_argument("--topic", required=True)
    r.add_argument("--apply", action="store_true")
    a = sub.add_parser("anchor").add_subparsers(dest="verb", required=True)
    a.add_parser("get").add_argument("terms", nargs="+")
    x = a.add_parser("add")
    x.add_argument("id")
    for name in ("--hook", "--wording", "--example"):
        x.add_argument(name, required=True)
    x.add_argument("--from", dest="from_", required=True)
    x.add_argument("--alias", action="append", default=[])
    x.add_argument("--replace", action="store_true")
    x.add_argument("--distinct", action="store_true")
    x = a.add_parser("freeze")
    x.add_argument("id")
    x.add_argument("term")
    x.add_argument("--ref")
    x.add_argument("--wording", default="")
    for verb, value in (("alias", "name"), ("seen", "text")):
        x = a.add_parser(verb)
        x.add_argument("id")
        x.add_argument(value)
    c = sub.add_parser("chatgpt").add_subparsers(dest="verb", required=True)
    c.add_parser("state")
    x = c.add_parser("mark")
    for name in ("--id", "--title", "--last", "--topic"):
        x.add_argument(name, required=True)
    x = c.add_parser("listed")
    x.add_argument("--at", required=True)
    x.add_argument("--projects-at")
    return p


def _run(o: argparse.Namespace) -> None:
    def show(data) -> None:
        print(json.dumps(data, ensure_ascii=False))

    if o.command == "brief":
        print("\n".join(brief(o.root, o.topic, date.today())))
    elif o.command == "rate":
        show(rate(o.root, o.topic, o.apply))
    elif o.command == "chatgpt":
        if o.verb == "state":
            show(chatgpt_state(o.root))
        elif o.verb == "mark":
            chatgpt_mark(o.root, o.id, o.title, o.last, o.topic)
        else:
            chatgpt_listed(o.root, o.at, o.projects_at)
    elif o.verb == "get":
        for term in o.terms:
            show({"term": term, **la.get(o.root, term)})
    elif o.verb == "add":
        show(asdict(la.add(o.root, o.id, o.hook, o.wording, o.example, o.from_, o.alias, o.replace, o.distinct)))
    elif o.verb == "freeze":
        show(asdict(la.freeze(o.root, o.id, o.term, o.ref, o.wording)))
    elif o.verb == "alias":
        show(asdict(la.alias(o.root, o.id, o.name)))
    else:
        show(asdict(la.seen(o.root, o.id, o.text)))


def main(argv: list[str] | None = None) -> int:
    options = _parser().parse_args(argv)
    try:
        _run(options)
    except (ValueError, la.AnchorExists) as e:
        print(e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
