#!/usr/bin/env python3
"""publish-page helper — validates local Engineering Journal pages and answers "can this go live?".

Stdlib only, so it runs under any python3 (Claude Code, Codex). quiz_check.py shares its
confidential list and frontmatter reader.

    python3 mcp-spike/publish_page.py validate <slug>
    python3 mcp-spike/publish_page.py check-live <relpath>
    python3 mcp-spike/publish_page.py validate-note <relpath>   (interactive HTML note)
    python3 mcp-spike/publish_page.py categories                (page categories in use, to reuse)

Each prints one JSON object: {"ok": bool, "errors": [str], "url": str|null}; validate adds
"warnings": [str], which never fail the check (a missing category, or one spelled like another).
"""

from __future__ import annotations

import difflib
import fnmatch
import json
import re
import sys
from pathlib import Path

PORT = 4870
MAX_PAGE_BYTES = 2 * 1024 * 1024
SLUG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
REQUIRED_KEYS = ("title", "description", "live", "created", "updated")
ALLOWED_PREFIXES = ("https:", "http:", "data:", "#", "mailto:")
REF_RE = re.compile(r"""(?:src|href)\s*=\s*["']([^"']+)["']""", re.IGNORECASE)
WIKI_RE = re.compile(r"\[\[([^\]|#]+)(?:[#|][^\]]*)?\]\]")
FOLDER_LINK_RE = re.compile(r"\]\(([^)\s]*(?:project-management|ecosystem)/([^/)\s]+)[^)]*)\)")
CONFIDENTIAL = "journal/confidential.yaml"


# ── tiny YAML subset ─────────────────────────────────────────────────────────────────────────

class YamlError(ValueError):
    pass


# A plain (unquoted) value may not start with these: a real YAML parser reads them as syntax.
_INDICATORS = "&*!|>%@`{"


def _quoted(s: str) -> str:
    q = s[0]
    if len(s) < 2 or s[-1] != q:
        raise YamlError(f"unclosed {q} quote in {s!r}")
    inner = s[1:-1]
    if q == "'":
        if re.search(r"(?<!')'(?!')", inner.replace("''", "")):
            raise YamlError(f"a ' inside a '...' value must be doubled ('') in {s!r}")
        return inner.replace("''", "'")
    if re.search(r'(?<!\\)"', inner):
        raise YamlError(f'a " inside a "..." value must be escaped (\\") in {s!r}')
    return re.sub(r'\\(["\\])', r"\1", inner)


def _scalar(raw: str):
    """One value, read the way a real YAML parser (the app uses YamlDotNet) would, or YamlError."""
    s = raw.strip()
    if s in ("", "~", "null"):
        return None
    if s == "true":
        return True
    if s == "false":
        return False
    if s[0] in "\"'":
        return _quoted(s)
    if s[0] in _INDICATORS or s[:2] in ("- ", "? ") or s in ("-", "?"):
        raise YamlError(f"{s!r} starts with YAML syntax ({s[0]}); quote the value")
    if ": " in s or s.endswith(":"):
        raise YamlError(f"{s!r} has ': ' or ends in ':', which YAML reads as a new key; quote the value")
    if " #" in s:
        raise YamlError(f"' #' starts a comment in YAML, so {s!r} would be cut short; quote the value")
    return s


def _flow_list(raw: str) -> list:
    inner = raw.strip()[1:-1]
    return [_scalar(x) for x in inner.split(",") if x.strip()]


def parse_simple_yaml(text: str) -> dict:
    """Flat mappings only: scalars, flow lists (may span lines), block lists of scalars."""
    lines = text.splitlines()
    out: dict = {}
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip() or line.lstrip().startswith("#"):
            i += 1
            continue
        m = re.match(r"^([A-Za-z_][\w-]*):(.*)$", line)
        if not m:
            raise YamlError(f"line {i + 1}: expected 'key: value'")
        key, rest = m.group(1), m.group(2).strip()
        start = i + 1
        i += 1
        try:
            i = _read_value(lines, i, key, rest, out)
        except YamlError as e:
            raise YamlError(f"line {start} ({key}): {e}") from None
    return out


def _read_value(lines: list[str], i: int, key: str, rest: str, out: dict) -> int:
    """Store key's value in out; return the index of the next unread line."""
    if rest.startswith("["):
        while rest.count("[") > rest.count("]"):
            if i >= len(lines):
                raise YamlError(f"unclosed list for {key}")
            rest += " " + lines[i].strip()
            i += 1
        out[key] = _flow_list(rest)
    elif rest == "":
        items = []
        while i < len(lines) and re.match(r"^\s*-\s", lines[i]):
            items.append(_scalar(lines[i].strip()[1:]))
            i += 1
        out[key] = items if items else None
    else:
        out[key] = _scalar(rest)
    return i


def looks_like_mapping(block: str) -> bool:
    """First non-blank line is "key:" — same predicate as the app's Frontmatter.LooksLikeMapping."""
    first = next((l for l in block.splitlines() if l.strip()), "")
    return re.match(r"^[A-Za-z_][\w-]*:", first) is not None


def split_frontmatter(text: str) -> tuple[dict | None, str]:
    """({}, text) unless the file opens with a real YAML mapping between two '---' lines.
    (None, text) when that block looks like a mapping but can't be read: such a note never goes live."""
    first, sep, rest = text.partition("\n")
    if first.rstrip("\r") != "---" or not sep:
        return {}, text
    lines = rest.split("\n")
    for n, line in enumerate(lines):
        if line.rstrip("\r") == "---":
            block = "\n".join(lines[:n])
            try:
                meta = parse_simple_yaml(block)
            except YamlError:
                return (None, text) if looks_like_mapping(block) else ({}, text)
            if not meta:
                return {}, text
            return meta, "\n".join(lines[n + 1:])
    return {}, text


# ── live rules ───────────────────────────────────────────────────────────────────────────────

def is_eligible_path(rel: str) -> bool:
    parts = rel.split("/")
    if parts[0] in ("journal", "knowledge") and rel.endswith(".md"):
        return True
    if parts[0] == "pages" and len(parts) == 3 and parts[2] == "page.yaml":
        return True
    return (len(parts) >= 4 and parts[0] == "project-management" and parts[2] == "Notes"
            and rel.endswith(".md"))


def load_confidential(root: Path):
    try:
        data = parse_simple_yaml((root / CONFIDENTIAL).read_text())
    except (OSError, YamlError):
        return None
    return {k: [str(x) for x in (data.get(k) or [])] for k in ("projects", "ecosystems", "patterns")}


def norm(name: str) -> str:
    """"Acme-POS", "AcmePos" and "acme pos" are the same name."""
    return re.sub(r"[\s_\-]+", "", name.lower())


def _blocked(conf: dict, slug: str) -> bool:
    n = norm(slug)
    names = {norm(x) for x in conf["projects"] + conf["ecosystems"]}
    return n in names or any(fnmatch.fnmatchcase(n, norm(p)) for p in conf["patterns"])


def _project_folder_exists(root: Path, slug: str) -> bool:
    """Exact folder name: APFS is case-insensitive, so is_dir() alone would accept "DemoApp"."""
    pm = root / "project-management"
    return pm.is_dir() and any(d.name == slug for d in pm.iterdir() if d.is_dir())


def live_status(root: Path, rel: str, meta: dict, body: str) -> tuple[bool, bool, str | None]:
    """(eligible, blocked, reason). Rule order matches the app's LiveEligibility.Check."""
    if not is_eligible_path(rel):
        return False, False, "agent store"
    conf = load_confidential(root)
    if conf is None:
        return False, True, "confidential list missing"
    parts = rel.split("/")
    if parts[0] == "project-management" and _blocked(conf, parts[1]):
        return False, True, f"{parts[1]} is confidential"
    project = meta.get("project")
    if project:
        if _blocked(conf, str(project)):
            return False, True, f"{project} is confidential"
        if not _project_folder_exists(root, str(project)):
            return False, True, f"project {project} not found on this laptop"
    eco = meta.get("ecosystem")
    if eco and _blocked(conf, str(eco)):
        return False, True, f"{eco} is confidential"
    tags = meta.get("tags") or []
    if isinstance(tags, str):
        tags = [tags]
    if "confidential" in [str(t) for t in tags]:
        return False, True, "tagged confidential"
    linked = [m.strip() for m in WIKI_RE.findall(body)] + [m[1] for m in FOLDER_LINK_RE.findall(body)]
    for slug in linked:
        if _blocked(conf, slug):
            return False, True, f"links to {slug}, which is confidential"
    return True, False, None


# ── page validation ──────────────────────────────────────────────────────────────────────────

def validate_page(root: Path, slug: str) -> dict:
    if not SLUG_RE.match(slug):
        return {"ok": False, "errors": [f"bad slug '{slug}': use lowercase letters, digits and hyphens"],
                "url": None}
    errors: list[str] = []
    folder = root / "pages" / slug
    index = folder / "index.html"
    if not index.is_file():
        errors.append("index.html missing")
    else:
        if index.stat().st_size > MAX_PAGE_BYTES:
            errors.append("index.html over 2 MB")
        html = index.read_text(errors="replace")
        for ref in REF_RE.findall(html):
            if not ref.startswith(ALLOWED_PREFIXES):
                errors.append(f"relative reference not allowed: {ref}")
    meta: dict = {}
    yaml_path = folder / "page.yaml"
    if not yaml_path.is_file():
        errors.append("page.yaml missing")
    else:
        try:
            meta = parse_simple_yaml(yaml_path.read_text())
        except YamlError as e:
            errors.append(f"page.yaml unreadable: {e}")
        for key in REQUIRED_KEYS:
            if meta and key not in meta:
                errors.append(f"page.yaml missing key: {key}")
        if meta.get("live") is True:
            _eligible, blocked, reason = live_status(root, f"pages/{slug}/page.yaml", meta, "")
            if blocked:
                errors.append(f"live not allowed: {reason}")
    warnings: list[str] = []
    if meta:
        category = meta.get("category")
        if category is None or (isinstance(category, str) and not category.strip()):
            warnings.append("no category: the page joins the Other stack on Pages; "
                            "reuse a name from `publish_page.py categories`")
        elif not isinstance(category, str):
            errors.append("category must be one name, e.g. category: Tech Watch")
        elif (near := near_category(root, slug, category)) is not None:
            warnings.append(f"category '{category.strip()}' looks like the existing '{near}': "
                            "use the same spelling so the pages share a stack")
    return {"ok": not errors, "errors": errors, "warnings": warnings,
            "url": f"http://localhost:{PORT}/pages/{slug}" if not errors else None}


# ── page categories ──────────────────────────────────────────────────────────────────────────

def _category_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", name.lower())


def categories(root: Path, skip: str | None = None) -> dict[str, int]:
    """Category name -> page count, over every readable page.yaml except `skip`."""
    counts: dict[str, int] = {}
    pages = root / "pages"
    for yaml_path in sorted(pages.glob("*/page.yaml")) if pages.is_dir() else []:
        if yaml_path.parent.name == skip:
            continue
        try:
            cat = parse_simple_yaml(yaml_path.read_text()).get("category")
        except (YamlError, OSError):
            continue
        if isinstance(cat, str) and cat.strip():
            name = " ".join(cat.split())
            counts[name] = counts.get(name, 0) + 1
    return counts


def near_category(root: Path, slug: str, category: str) -> str | None:
    """An existing category this one is a case, spacing or spelling variant of; None when it is new or exact."""
    name = " ".join(category.split())
    existing = categories(root, skip=slug)
    if name in existing:
        return None
    key = _category_key(name)
    for other in existing:
        okey = _category_key(other)
        if okey == key or (key and okey and difflib.SequenceMatcher(None, key, okey).ratio() >= 0.85):
            return other
    return None


def list_categories(root: Path) -> dict:
    counts = categories(root)
    return {"ok": True, "errors": [], "url": None,
            "categories": [{"name": n, "pages": c} for n, c in sorted(counts.items(), key=lambda x: (-x[1], x[0]))]}


def validate_html_note(root: Path, rel: str) -> dict:
    """An interactive HTML note beside markdown notes: same self-contained rules as a page."""
    errors: list[str] = []
    if rel.split("/")[0] not in ("knowledge", "journal") or not rel.endswith(".html"):
        errors.append("HTML notes live under knowledge/ or journal/")
    path = root / rel
    if not path.is_file():
        return {"ok": False, "errors": errors + ["not found"], "url": None}
    if path.stat().st_size > MAX_PAGE_BYTES:
        errors.append("over 2 MB")
    for ref in REF_RE.findall(path.read_text(errors="replace")):
        if not ref.startswith(ALLOWED_PREFIXES):
            errors.append(f"relative reference not allowed: {ref}")
    return {"ok": not errors, "errors": errors, "url": f"http://localhost:{PORT}/notes/{rel}" if not errors else None}


def check_live(root: Path, rel: str) -> dict:
    path = root / rel
    if not path.is_file():
        return {"ok": False, "errors": [f"{rel} not found"], "url": None}
    text = path.read_text(errors="replace")
    if rel.endswith("page.yaml"):
        meta, body = parse_simple_yaml(text), ""
    else:
        meta, body = split_frontmatter(text)
        if meta is None:
            return {"ok": False, "errors": ["frontmatter unreadable"], "url": None}
    eligible, _blocked, reason = live_status(root, rel, meta, body)
    return {"ok": eligible, "errors": [] if eligible else [reason], "url": None}


def main(argv: list[str]) -> int:
    root = Path(__file__).resolve().parents[1]
    if len(argv) == 2 and argv[1] == "categories":
        print(json.dumps(list_categories(root)))
        return 0
    if len(argv) != 3 or argv[1] not in ("validate", "check-live", "validate-note"):
        print(__doc__.strip(), file=sys.stderr)
        return 2
    command = {"validate": validate_page, "check-live": check_live, "validate-note": validate_html_note}[argv[1]]
    result = command(root, argv[2])
    print(json.dumps(result))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
