"""Everything `save project` needs to read about one project, printed in a single call. Stdlib only.

save-project-management used to spend three or four tool calls finding the project folder, working out
which way its Timeline runs, reading the last entries for the drift check and grepping the docs for
the session's topics. Each call re-reads the whole conversation, so this script prints all of it at once.

CLI (paths are relative to the memory root):
    python3 mcp-spike/pm_context.py [--root DIR] [--today YYYY-MM-DD] PROJECT [--grep "word,word"]

PROJECT is a folder under project-management/, matched exactly first, then case-insensitively by
substring. Exit 0 with the context, 1 when no project matches, 2 when several do (candidates printed).
"""

from __future__ import annotations

import argparse
import re
import sys
from datetime import date
from pathlib import Path

PM = "project-management"
DATE_H2 = re.compile(r"^## (\d{4}-\d{2}-\d{2})\b.*$", re.M)
ANY_H2 = re.compile(r"^## ", re.M)
LINE_CAP = 300
ENTRY_LINE_CAP = 80
MATCH_CAP = 40


def projects(root: Path) -> list[str]:
    base = root / PM
    if not base.is_dir():
        return []
    return sorted(p.name for p in base.iterdir() if p.is_dir() and not p.name.startswith(("_", ".")))


def resolve(root: Path, name: str) -> tuple[str | None, list[str]]:
    """(project, []) on one match, (None, the matches) on several, (None, []) on none."""
    names = projects(root)
    if name in names:
        return name, []
    hits = [n for n in names if name.lower() in n.lower()]
    return (hits[0], []) if len(hits) == 1 else (None, hits)


def timeline_facts(text: str, today: str) -> dict:
    """Order of the dated `## YYYY-MM-DD` sections, whether today has one, and the last two entries."""
    heads = [(m.start(), m.group(1)) for m in DATE_H2.finditer(text)]
    dates = [d for _, d in heads]
    if len(dates) < 2 or dates[0] == dates[-1]:
        order = "unknown (fewer than two dates: append at the end)"
    else:
        order = "oldest-first (append at the end)" if dates[0] < dates[-1] else "newest-first (insert at the top)"
    sections = []
    for i, (start, d) in enumerate(heads):
        nxt = ANY_H2.search(text, start + 3)
        stop = nxt.start() if nxt else len(text)
        sections.append((d, text[start:stop].rstrip("\n")))
    recent = sections[-2:] if order.startswith("oldest") or order.startswith("unknown") else sections[:2]
    return {"order": order, "entries": len(heads), "today": today in dates, "recent": recent}


def _cut(line: str) -> str:
    return line if len(line) <= LINE_CAP else line[:LINE_CAP] + " …"


def doc_files(root: Path, project: str, ecosystems: list[str]) -> list[Path]:
    base = root / PM / project
    files = sorted(p for p in base.glob("*.md") if p.name != "Timeline.md")
    files += sorted(base.glob("Features/*/Overview.md"))
    for slug in ecosystems:
        files += [root / "ecosystem" / slug / "map.md"] + sorted((root / "ecosystem" / slug / "features").glob("*.md"))
    return [f for f in files if f.is_file()]


def ecosystems_of(root: Path, project: str) -> list[str]:
    word = re.compile(rf"(?<![\w-]){re.escape(project)}(?![\w-])", re.I)
    return sorted(m.parent.name for m in (root / "ecosystem").glob("*/map.md")
                  if word.search(m.read_text(encoding="utf-8")))


def learning_topics(root: Path, project: str) -> list[str]:
    line = re.compile(rf"^- `{re.escape(project)}`", re.M)
    return sorted(p.parent.name for p in (root / "learning").glob("*/Projects.md")
                  if not p.parent.name.startswith("_") and line.search(p.read_text(encoding="utf-8")))


def matches(root: Path, files: list[Path], words: list[str]) -> list[str]:
    if not words:
        return []
    pat = re.compile("|".join(re.escape(w) for w in words), re.I)
    out = []
    for f in files:
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if pat.search(line):
                out.append(f"{f.relative_to(root)}:{n}: {_cut(line.strip())}")
    return out


def render(root: Path, project: str, words: list[str], today: str) -> str:
    base = root / PM / project
    eco = ecosystems_of(root, project)
    out = [f"project: {project} ({PM}/{project})",
           "files: " + (" ".join(sorted(p.name for p in base.glob("*.md"))) or "(none)")]
    tl = base / "Timeline.md"
    if tl.is_file():
        facts = timeline_facts(tl.read_text(encoding="utf-8"), today)
        out.append(f"timeline: {tl.relative_to(root)} · {facts['entries']} dated entries · order {facts['order']}"
                   f" · today ({today}) {'has a section: append to it' if facts['today'] else 'has no section yet'}")
    else:
        facts = None
        out.append("timeline: MISSING — warn and stop; never create it silently")
    feats = sorted(p.parent.name for p in base.glob("Features/*/Overview.md"))
    out.append("features with an Overview: " + (", ".join(feats) or "(none)"))
    out.append("ecosystems: " + (", ".join(f"{s} (ecosystem/{s}/map.md)" for s in eco) or "(none)"))
    out.append("learning topics linking it: " + (", ".join(learning_topics(root, project)) or "(none)"))
    out.append("sync: " + ("on (device/sync.md exists)" if (root / "device" / "sync.md").is_file() else "off"))
    if facts and facts["recent"]:
        out += ["", "--- last two timeline entries (for the drift check) ---"]
        lines = [_cut(ln) for _, body in facts["recent"] for ln in body.splitlines()]
        out += lines[:ENTRY_LINE_CAP] + ([f"… {len(lines) - ENTRY_LINE_CAP} more lines"] if len(lines) > ENTRY_LINE_CAP else [])
    if words:
        hits = matches(root, doc_files(root, project, eco), words)
        out += ["", f"--- doc lines matching: {', '.join(words)} ---"]
        out += hits[:MATCH_CAP] or ["(no matches)"]
        if len(hits) > MATCH_CAP:
            out.append(f"… {len(hits) - MATCH_CAP} more matches")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="pm_context.py", description="One-call project context for save project")
    ap.add_argument("--root", default=str(Path(__file__).resolve().parents[1]))
    ap.add_argument("--today", default=date.today().isoformat())
    ap.add_argument("project")
    ap.add_argument("--grep", default="", help="comma-separated words to find in the project's docs")
    args = ap.parse_args(argv)
    root = Path(args.root)
    project, candidates = resolve(root, args.project)
    if project is None and candidates:
        print(f"several projects match '{args.project}': {', '.join(candidates)} — ask which one")
        return 2
    if project is None:
        print(f"no project matches '{args.project}'. Projects: {', '.join(projects(root)) or '(none)'}")
        return 1
    words = [w.strip() for w in args.grep.split(",") if w.strip()]
    print(render(root, project, words, args.today))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
