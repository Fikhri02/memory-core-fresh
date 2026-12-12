#!/usr/bin/env python3
"""Anchors — the one example each concept is remembered by.

`learning/anchors.md` holds them. When a concept has no entry there, the hooks already written in the
knowledge notes are used: `## Memory hooks` items and `> **Remember it: …**` callouts. The first anchor
wins, so nothing here replaces one unless asked to. Knowledge notes are only ever read.

Stdlib only. Called by learning.py and quiz_concepts.py; it has no command line of its own.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

ANCHORS = "learning/anchors.md"
TEMPLATE = "learning/_template/anchors.md"
FIELDS = ("Aliases", "Hook", "Wording", "Example", "From", "Seen elsewhere")
MAX_CANDIDATES = 8

_LETTER_PREFIX = re.compile(r"^\s*[A-Za-z]\s+[—–-]\s+")
_HEADING = re.compile(r"^#{1,6}\s+(.*?)\s*#*\s*$")
_ENTRY = re.compile(r"^## (\S.*?)\s*$")
_FIELD = re.compile(r"^- \*\*([^*]+)\*\*:\s*(.*)$")
_ITEM = re.compile(r"^[-*] \*\*(.+?)\*\*\s*[—–:-]?\s*(.+)$")
_ROW = re.compile(r"^\|\s*\*\*(.+?)\*\*\s*\|\s*(.+?)\s*\|\s*$")
_CALLOUT = re.compile(r"^> \*\*Remember it:\s*(.+)$")
_FENCE = re.compile(r"^\s*(```|~~~)")


class AnchorExists(Exception):
    """The concept already has an anchor; the message names it."""


@dataclass(frozen=True)
class Anchor:
    id: str
    aliases: tuple[str, ...] = ()
    hook: str = ""
    wording: str = ""
    example: str = ""
    from_: str = ""
    seen: tuple[str, ...] = ()


@dataclass(frozen=True)
class Hook:
    """A hook found in a knowledge note."""
    label: str
    hook: str
    note: str       # path from the root
    example: str    # the note, with the section it explains when there is one
    kind: str       # "Memory hooks" or "Remember it"


# ── words ────────────────────────────────────────────────────────────────────────────────────

def norm(text: str) -> str:
    """Lower case, single spaces, no punctuation; "L — Liskov" reads as "liskov"."""
    t = _LETTER_PREFIX.sub("", text).lower().replace("c#", "csharp").replace("f#", "fsharp").replace("c++", "cpp")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())


def tokens(text: str) -> frozenset[str]:
    """The words of norm(), with a plural "s" dropped so "saga" finds "Sagas"."""
    return frozenset(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
                     for w in norm(text).split())


def slug(text: str) -> str:
    return norm(text).replace(" ", "-")


def _full(a: frozenset[str], b: frozenset[str]) -> bool:
    return bool(a) and bool(b) and (a <= b or b <= a)


def _line(text: str) -> str:
    return " ".join(str(text).split())


# ── anchors.md ───────────────────────────────────────────────────────────────────────────────

def _blocks(text: str) -> tuple[list[str], list[tuple[str, list[str]]]]:
    """(lines before the first entry, [(id, the entry's lines)]). Headings in comments and fences don't count."""
    head: list[str] = []
    blocks: list[tuple[str, list[str]]] = []
    comment = fence = False
    for line in text.splitlines():
        opens = not comment and not fence and "<!--" in line
        if _FENCE.match(line) and not comment:
            fence = not fence
        m = None if comment or fence or opens else _ENTRY.match(line)
        if m:
            blocks.append((m[1], [line]))
        else:
            (blocks[-1][1] if blocks else head).append(line)
        if comment or opens:
            comment = "-->" not in (line.split("<!--", 1)[1] if opens else line)
    return head, blocks


def _parse(id: str, lines: list[str]) -> Anchor:
    got: dict[str, list[str]] = {}
    for line in lines:
        m = _FIELD.match(line)
        if m and m[1] in FIELDS and m[2].strip():
            got.setdefault(m[1], []).append(m[2].strip())
    one = {k: v[0] for k, v in got.items()}
    return Anchor(id, tuple(a.strip() for a in one.get("Aliases", "").split(",") if a.strip()), one.get("Hook", ""),
                  one.get("Wording", ""), one.get("Example", ""), one.get("From", ""), tuple(got.get("Seen elsewhere", [])))


def _read(root: Path) -> str | None:
    try:
        return (root / ANCHORS).read_text(encoding="utf-8")
    except FileNotFoundError:
        return None


def load(root: Path) -> dict[str, Anchor]:
    out: dict[str, Anchor] = {}
    for id, lines in _blocks(_read(root) or "")[1]:
        out.setdefault(id, _parse(id, lines))                     # two entries with one name: the first wins
    return out


def canonical(anchors: dict[str, Anchor], name: str) -> str | None:
    """The concept id this name belongs to: an exact match on an id or an alias."""
    n = norm(name)
    if not n:
        return None
    for id in anchors:
        if norm(id) == n:
            return id
    return next((id for id, a in anchors.items() if any(norm(x) == n for x in a.aliases)), None)


def _render(a: Anchor) -> list[str]:
    values = [("Aliases", ", ".join(a.aliases)), ("Hook", a.hook), ("Wording", a.wording), ("Example", a.example),
              ("From", a.from_)] + [("Seen elsewhere", s) for s in a.seen]
    return [f"- **{k}**: {v}" for k, v in values if v]


def _save(root: Path, anchor: Anchor) -> Anchor:
    """Write one entry, leaving every other line of the file as it was."""
    text = _read(root)
    if text is None:
        template = root / TEMPLATE
        text = template.read_text(encoding="utf-8") if template.is_file() else "# Anchors\n"
    head, blocks = _blocks(text)
    for i, (id, lines) in enumerate(blocks):
        if id == anchor.id:
            kept = [l for l in lines[1:] if not ((m := _FIELD.match(l)) and m[1] in FIELDS)]
            blocks[i] = (id, [lines[0], *_render(anchor), *kept])
            break
    else:
        last = blocks[-1][1] if blocks else head
        if last and last[-1].strip():
            last.append("")
        blocks.append((anchor.id, [f"## {anchor.id}", *_render(anchor)]))
    path = root / ANCHORS
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text("\n".join(head + [l for _, lines in blocks for l in lines]).rstrip("\n") + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return anchor


# ── knowledge notes ──────────────────────────────────────────────────────────────────────────

def _knowledge(root: Path) -> tuple[list[Hook], list[Hook], list[tuple[str, str]]]:
    """(Memory hooks, Remember-it callouts, [(heading, note)]) over knowledge/**/*.md."""
    hooks: list[Hook] = []
    callouts: list[Hook] = []
    sections: list[tuple[str, str]] = []
    base = root / "knowledge"
    for path in sorted(base.rglob("*.md")) if base.is_dir() else []:
        rel = path.relative_to(root).as_posix()
        items: list[tuple[str, str]] = []
        headings: list[str] = []
        fence = False
        callout: list[str] | None = None
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines() + [""]:
            if callout is not None:
                if line.startswith("> ") and not _CALLOUT.match(line):
                    callout.append(line[2:])
                    continue
                heading = headings[-1] if headings else ""
                where = f"{rel} § {heading}" if heading else rel
                callouts.append(Hook(heading, _line(" ".join(callout)).replace("**", "", 1), rel, where, "Remember it"))
                callout = None
            if _FENCE.match(line):
                fence = not fence
                continue
            if fence:
                continue
            if h := _HEADING.match(line):
                headings.append(h[1])
            elif m := _CALLOUT.match(line):
                callout = [m[1]]
            elif headings and norm(headings[-1]) == "memory hooks":
                if m := _ITEM.match(line):
                    items.append((m[1].rstrip(":"), m[2].strip()))
                elif m := _ROW.match(line):
                    items.append((m[2], m[1]))
        content = [h for h in headings if norm(h) != "memory hooks"]
        for label, text in items:
            exact = [h for h in content if norm(h) == norm(label)]
            near = exact or [h for h in content if _full(tokens(h), tokens(label))]
            hooks.append(Hook(label, text, rel, f"{rel} § {near[0]}" if len(near) == 1 else rel, "Memory hooks"))
        if not rel.startswith("knowledge/practice/"):
            sections += [(h, rel) for h in content]
    return hooks, callouts, sections


def _best(hits: list[Hook], terms: list[str]) -> list[Hook]:
    """Narrow several matches: the exact name, then the note called after the term."""
    names = {norm(t) for t in terms}
    for pick in ([h for h in hits if norm(h.label) in names],
                 [h for h in hits if norm(Path(h.note).stem) in names]):
        if pick:
            hits = pick
        if len(hits) == 1:
            break
    return hits


def _exact(hits: list[Hook], terms: list[str]) -> bool:
    return any(norm(h.label) in {norm(t) for t in terms} for h in hits)


def _matching(found: list[Hook], terms: list[str]) -> list[Hook]:
    return [h for h in found if any(_full(tokens(t), tokens(h.label)) for t in terms)]


def _result(id: str, source: str, match: str = "", *, anchor: Anchor | None = None, hits: list[Hook] | None = None,
            candidates: list[dict] | None = None) -> dict:
    r = {"id": id, "hook": "", "wording": "", "example": "", "from": "", "source": source, "match": match, "candidates": []}
    if anchor:
        r.update(hook=anchor.hook, wording=anchor.wording, example=anchor.example)
        r["from"] = anchor.from_
    elif hits and len(hits) == 1:
        r.update(hook=hits[0].hook, example=hits[0].example)
        r["from"] = f"knowledge {hits[0].kind} · {Path(hits[0].note).name}"
    elif hits:
        candidates = [{"label": h.label, "hook": h.hook, "example": h.example} for h in hits]
    if candidates:
        r["candidates"] = candidates[:MAX_CANDIDATES]
        if len(candidates) > MAX_CANDIDATES:
            r["more"] = len(candidates) - MAX_CANDIDATES
    return r


def get(root: Path, term: str) -> dict:
    """The anchor for a term. `source` says how sure to be: anchors, knowledge, near, section or none."""
    anchors = load(root)
    id = canonical(anchors, term)
    if id and anchors[id].hook:
        return _result(id, "anchors", "exact", anchor=anchors[id])
    terms = [term, *([id, *anchors[id].aliases] if id else [])]
    id = id or slug(term)
    hooks, callouts, sections = _knowledge(root)

    full = _matching(hooks, terms)
    if not _exact(full, terms):
        partial = [a for a in anchors.values() if a.hook
                   and any(_full(tokens(t), tokens(n)) for t in terms for n in (a.id, *a.aliases))]
        if len(partial) == 1:
            return _result(partial[0].id, "anchors", "partial", anchor=partial[0])
        if partial:
            return _result(id, "anchors", "partial",
                           candidates=[{"label": a.id, "hook": a.hook, "example": a.example} for a in partial])
    for found in (full, _matching(callouts, terms)):
        if found:
            return _result(id, "knowledge", "exact" if _exact(found, terms) else "partial", hits=_best(found, terms))

    near = [h for h in hooks for t in terms
            if tokens(t) and tokens(t) <= tokens(f"{h.label} {h.hook}") and tokens(t) & tokens(h.label)]
    if near:
        return _result(id, "near", "partial", candidates=[
            {"label": h.label, "hook": h.hook, "example": h.example} for h in dict.fromkeys(near)])
    found = [(h, note) for h, note in sections if any(tokens(t) and tokens(t) <= tokens(h) for t in terms)]
    if found:
        r = _result(id, "section", "partial", candidates=[
            {"label": h, "hook": "", "example": f"{note} § {h}"} for h, note in found])
        if len(found) == 1:
            r["example"] = r["candidates"][0]["example"]
        return r
    return _result(id, "none")


# ── writes ───────────────────────────────────────────────────────────────────────────────────

def _with_aliases(anchors: dict[str, Anchor], id: str, names: list[str], *, strict: bool = True) -> tuple[str, ...]:
    """The entry's aliases plus these names. A name that belongs to another concept is refused, or skipped."""
    out = list(anchors[id].aliases) if id in anchors else []
    for name in (_line(n).replace(",", "") for n in names):
        owner = canonical(anchors, name)
        if owner and owner != id:
            if strict:
                raise AnchorExists(f"'{name}' already belongs to {owner}")
            continue
        if norm(name) and norm(name) != norm(id) and norm(name) not in {norm(a) for a in out}:
            out.append(name)
    return tuple(out)


def _with_seen(a: Anchor | None) -> tuple[str, ...]:
    return a.seen if a else ()


def add(root: Path, id: str, hook: str, wording: str, example: str, from_: str, aliases=(), replace: bool = False,
        distinct: bool = False, today: str | None = None) -> Anchor:
    """A new anchor. Refused when the concept has one, here or in the knowledge notes, unless replace is set.
    distinct skips the knowledge check, for a concept whose name only looks like an existing hook's."""
    today = today or date.today().isoformat()
    if not _line(hook) or not slug(id):
        raise ValueError("an anchor needs an id and a hook")
    anchors = load(root)
    id = canonical(anchors, id) or slug(id)
    old = anchors.get(id)
    names = [id, *(old.aliases if old else ()), *aliases]
    extra = list(aliases)
    seen_before = list(_with_seen(old))
    if old and old.hook:
        if not replace:
            raise AnchorExists(f"{id} already has the anchor: {old.hook}")
        seen_before.append(_earlier(today, old.hook, old.example))
    elif not distinct:
        hooks, callouts, _ = _knowledge(root)
        hits = _matching(hooks, names) or _matching(callouts, names)
        hits = _best(hits, names)
        if hits and not replace:
            raise AnchorExists(f"{id} already has a hook in your notes: {hits[0].hook} ({hits[0].example})")
        if len(hits) == 1:
            seen_before.append(_earlier(today, hits[0].hook, hits[0].example))
            extra += _names_of(hits[0])
    known = _with_aliases(anchors, id, list(aliases))
    known = tuple(dict.fromkeys([*known, *_with_aliases(anchors, id, extra, strict=False)]))
    return _save(root, Anchor(id, known, _line(hook), _line(wording), _line(example), _line(from_), tuple(seen_before)))


def _earlier(today: str, hook: str, example: str) -> str:
    return f"earlier anchor until {today}: {hook} ({example})" if example else f"earlier anchor until {today}: {hook}"


def _names_of(h: Hook) -> list[str]:
    """What else a person would type for this hook: its label and the section it explains."""
    section = h.example.split(" § ", 1)[1] if " § " in h.example else ""
    return [n for n in (h.label, _LETTER_PREFIX.sub("", section)) if n and len(n) <= 60]


def freeze(root: Path, id: str, term: str, ref: str | None = None, wording: str = "", today: str | None = None) -> Anchor:
    """Copy a knowledge hook into anchors.md word for word. ref (a label or an example) picks one of several.
    A hook for something wider than the concept ("DI lifetimes" for "transient di") lends its picture, not its name."""
    today = today or date.today().isoformat()
    anchors = load(root)
    id = canonical(anchors, id) or slug(id)
    old = anchors.get(id)
    if old and old.hook:
        return old
    hooks, callouts, _ = _knowledge(root)
    names = [term, id, *(old.aliases if old else ())]
    if ref:
        hits = [h for h in hooks + callouts if norm(ref) == norm(h.label) or ref == h.example]
    else:
        hits = _best(_matching(hooks, names) or _matching(callouts, names), names)
    if not hits:
        raise ValueError(f"no hook in the knowledge notes for '{ref or term}'")
    if len({h.hook for h in hits}) > 1:
        raise ValueError(f"'{ref or term}' matches several hooks, name one with ref: " + "; ".join(h.label for h in hits))
    hit = hits[0]
    same = not ref or bool(_matching([hit], names))
    known = _with_aliases(anchors, id, [term, *(_names_of(hit) if same else ())], strict=False)
    return _save(root, Anchor(id, known, hit.hook, _line(wording) or (old.wording if old else ""), hit.example,
                              f"knowledge {hit.kind} · {Path(hit.note).name} · frozen {today}", _with_seen(old)))


def alias(root: Path, id: str, name: str) -> Anchor:
    """Another name for a concept. The concept needs no anchor yet."""
    anchors = load(root)
    id = canonical(anchors, id) or slug(id)
    old = anchors.get(id, Anchor(id))
    known = _with_aliases(anchors, id, [name])
    if id in anchors and known == old.aliases:
        return old
    return _save(root, Anchor(id, known, old.hook, old.wording, old.example, old.from_, old.seen))


def seen(root: Path, id: str, text: str) -> Anchor:
    """Record an example that was met elsewhere and not adopted."""
    anchors = load(root)
    found = canonical(anchors, id)
    if not found:
        raise ValueError(f"no anchor called '{id}'")
    a = anchors[found]
    return _save(root, Anchor(a.id, a.aliases, a.hook, a.wording, a.example, a.from_, (*a.seen, _line(text))))
