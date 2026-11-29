#!/usr/bin/env python3
"""Merge, dedupe, baseline and render an audit run into the report the user reads.

Reads a run folder written by audit_scan.py and the audit skill, writes
outputs/<project>/audit/<date>-<mode>[-<slug>].md and .json, and prints the .md path.
The report never calls a codebase clean: it always states coverage and what was suppressed.

Usage:
    python3 mcp-spike/audit_report.py --run DIR [--root ROOT] [--baseline FILE.json]

"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_findings as af  # noqa: E402
from audit_findings import Finding  # noqa: E402
from usage_report import mask_secrets  # noqa: E402

SECTION_VULNS = "Vulnerabilities and weaknesses"
SECTION_GAPS = "Gaps against your docs"
SECTION_SUGGESTIONS = "Expected but missing (suggestions)"
SECTION_SUPPRESSED = "Suppressed and refuted"
SECTION_CHANGES = "Changes since last audit"
SECTION_NOT_COVERED = "Not covered"
VERDICT_RANK = {"proven": 4, "plausible": 3, "advisory": 2, "n/a": 1, "refuted": 0}
NEARBY = 3
KEEP_CONFIDENCE = 7


def _near(a: Finding, b: Finding) -> bool:
    """Same problem reported twice: vulnerabilities/weaknesses only — gaps and suggestions are distinct
    by their requirement or claim, so they only ever merge on an exact id."""
    if a.kind not in ("vulnerability", "weakness") or b.kind not in ("vulnerability", "weakness"):
        return False
    return (a.line is not None and b.line is not None and abs(a.line - b.line) <= NEARBY
            and a.category == b.category and af.normalise_path(a.file) == af.normalise_path(b.file))


def _same_spot(hit: Finding, other: Finding) -> bool:
    """A scanner hit and a lens/verifier finding about the same place: same file, within NEARBY lines,
    same rule or same category. Lineless hits only match on id."""
    return (hit.line is not None and other.line is not None and abs(hit.line - other.line) <= NEARBY
            and af.normalise_path(hit.file) == af.normalise_path(other.file)
            and (hit.rule == other.rule or hit.category == other.category))


def merge(scanner: list[Finding], lens: list[Finding]) -> list[Finding]:
    """Lens findings first; scanner findings and near-duplicates fold into them (sources unioned)."""
    merged: list[tuple[Finding, bool]] = []  # (finding, from_lens)
    for f, from_lens in [(af.finalise(x), True) for x in lens] + [(af.finalise(x), False) for x in scanner]:
        target = next((i for i, (m, _) in enumerate(merged) if m.id == f.id or _near(m, f)), None)
        if target is None:
            merged.append((f, from_lens))
            continue
        m, m_lens = merged[target]
        sources = sorted(set(m.sources) | set(f.sources))
        verdict = m.verdict if m_lens else max((m.verdict, f.verdict), key=lambda v: VERDICT_RANK.get(v, 0))
        merged[target] = (af.finalise(replace(m, sources=sources, verdict=verdict)), m_lens or from_lens)
    return [m for m, _ in merged]


def _tool_ran(source: str, coverage: dict) -> bool:
    """Did the scanner behind a source ("osv-scanner:GHSA-1", "npm:x") run this time? Lens sources always count."""
    prefix = source.split(":", 1)[0]
    if prefix == "lens":
        return True
    tools = [k for k in coverage if prefix and (prefix == k or prefix in k)]
    return any(coverage[k].get("status") == "ran" for k in tools)


def apply_baseline(findings: list[Finding], previous: list[Finding], in_scope: set[str] | None,
                   coverage: dict | None = None, unchecked: set[str] | None = None):
    """(current with status new/open plus carried 'not re-checked', fixed) against the previous audit.
    An old finding is "fixed" only if this run looked again: its file was in scope and not left unchecked
    (run limit, pass limit), and at least one of its sources ran (lens, or a scanner whose status is "ran")."""
    previous = [replace(p, id=af.fingerprint(p)) for p in previous]  # older reports may hold ids from an older formula
    prev_ids = {p.id for p in previous}
    current = [replace(f, status="open" if f.id in prev_ids else "new") for f in findings]
    now_ids = {f.id for f in current}
    scope = None if in_scope is None else {af.normalise_path(x) for x in in_scope}
    fixed = []
    for p in previous:
        if p.id in now_ids or p.status == "fixed" or p.kind == "suggestion":
            continue  # suggestions are unverified opinion: one not raised again is not "fixed"
        path = af.normalise_path(p.file)
        rechecked = ((scope is None or path in scope)
                     and path not in {af.normalise_path(x) for x in unchecked or ()}
                     and (coverage is None or not p.sources or any(_tool_ran(src, coverage) for src in p.sources)))
        if rechecked:
            fixed.append(replace(p, status="fixed"))
        else:
            current.append(replace(p, status="not re-checked"))
    return current, fixed


def _where(f: Finding) -> str:
    if not f.file:
        return ""
    return f"`{f.file}:{f.line}`" if f.line else f"`{f.file}`"


def render(meta: dict, findings: list[Finding], suppressed: list[Finding], coverage: dict, fixed: list[Finding],
           unverified_scanner: list[Finding] | None = None) -> str:
    unverified_scanner = unverified_scanner or []
    live = [f for f in findings if f.status != "not re-checked"]
    carried = [f for f in findings if f.status == "not re-checked"]
    vulns = sorted((f for f in live if f.kind in ("vulnerability", "weakness")),
                   key=lambda f: (af.SEVERITY_ORDER.index(f.severity) if f.severity in af.SEVERITY_ORDER else 9, f.file))
    gaps = [f for f in live if f.kind == "gap" and (f.requirement or {}).get("status", "missing") != "satisfied"]
    suggestions = [f for f in live if f.kind == "suggestion"]

    counts = {s: sum(1 for f in vulns if f.severity == s) for s in af.SEVERITY_ORDER}
    if vulns:
        head = f"{len(vulns)} findings: " + " · ".join(f"{n} {s}" for s, n in counts.items() if n)
    else:
        head = "0 proven findings in the checked scope"
    slug = f" · {meta['slug']}" if meta.get("slug") else ""
    scanners = " ".join(f"{tool} {'✓' if c.get('status') == 'ran' else '✗ (' + c.get('status', '?') + ')'}"
                        for tool, c in coverage.items())
    out = [f"# Audit — {meta.get('project', '?')} · {meta.get('mode', '?')}{slug} · {meta.get('date', '?')}", "",
           f"**Verdict:** {head} · {len(gaps)} gaps against your docs · {len(suggestions)} suggestions · "
           f"{len(suppressed)} suppressed", "",
           f"**Coverage:** {meta.get('files_in_scope', '?')} files · {meta.get('entry_points', '?')} entry points traced · "
           f"network {meta.get('network', 'online')}"
           + (f" · base `{meta['base']}`" if meta.get("base") else "") + f" · scanners: {scanners or 'none'}", ""]

    out += [f"## {SECTION_VULNS}", ""]
    if not vulns:
        out += ["_None proven in the checked scope. See Coverage and Not covered for what was and wasn't checked._", ""]
    for f in vulns:
        out.append(f"### [{f.severity}] {f.title} — {_where(f)} · {f.status or 'new'} · `{f.id}`")
        if f.evidence:
            out.append(f"- **Evidence:** {f.evidence}")
        out.append(f"- **Verdict:** {f.verdict} (confidence {f.confidence}) · **sources:** {', '.join(f.sources) or '—'}")
        if f.fix_hint:
            out.append(f"- **Fix:** {f.fix_hint}")
        out.append("")

    out += [f"## {SECTION_GAPS}", ""]
    if gaps:
        out += ["| Requirement | Source | Status | Where | ID |", "|---|---|---|---|---|"]
        for f in gaps:
            req = f.requirement or {}
            text = (req.get("text") or f.title).replace("|", "\\|")
            out.append(f"| {text} | {req.get('source', '')} | {req.get('status', 'missing')} | {_where(f)} | `{f.id}` |")
    else:
        out.append("_No gaps found against the documents read in the checked scope._")
    out.append("")

    out += [f"## {SECTION_SUGGESTIONS}", "",
            "_Opinion about what a system like this usually has — not verified, never a vulnerability._", ""]
    out += [f"- {f.title}" + (f" — {f.evidence}" if f.evidence else "") for f in suggestions] or ["_None._"]
    out.append("")

    out += [f"## {SECTION_SUPPRESSED}", ""]
    reasons: dict[str, list[str]] = {}
    for f in suppressed:
        reasons.setdefault(f.fix_hint or f.verdict or "refuted", []).append(f.id)
    out += [f"- {len(ids)} × {reason}: {', '.join(f'`{i}`' for i in ids)}" for reason, ids in reasons.items()] or ["_None._"]
    out.append("")

    new = sum(1 for f in live if f.status == "new")
    opened = sum(1 for f in live if f.status == "open")
    out += [f"## {SECTION_CHANGES}", "", f"{new} new · {opened} open · {len(fixed)} fixed · {len(carried)} not re-checked", ""]
    out += [f"- fixed: {f.title} — {_where(f)} · `{f.id}`" for f in fixed]
    out += [f"- not re-checked (outside this scope, unchecked this run, or its scanner did not run): {f.title} — {_where(f)} · `{f.id}`" for f in carried]
    if fixed or carried:
        out.append("")

    out += [f"## {SECTION_NOT_COVERED}", ""]
    items = [mask_secrets(str(x)) for x in meta.get("not_covered") or []]
    items += [f"Unverified: {mask_secrets(str(u.get('title', '')))} — {u.get('file', '')} ({u.get('reason', 'run limit')})"
              for u in meta.get("unverified") or []]
    items += [f"Unverified scanner hit: {f.title} — {_where(f)}" for f in unverified_scanner]
    items += [f"{tool}: {c.get('status')}" + (f" — {c.get('detail')}" if c.get("detail") else "")
              for tool, c in coverage.items() if c.get("status") != "ran"]
    out += [f"- {x}" for x in items] or ["_Nothing recorded._"]
    out.append("")
    return "\n".join(out)


_STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}(-\d{4})?$")


def _slug(meta: dict) -> str:
    raw = re.sub(r"[^a-z0-9]+", "-", str(meta.get("slug") or "").lower()).strip("-")
    return f"-{raw}" if raw else ""


def report_paths(root: Path, meta: dict) -> tuple[Path, Path]:
    """outputs/<project>/audit/<date>[-<HHMM>]-<mode>[-<slug>] — the time keeps a same-day re-run from
    overwriting the earlier report (and from losing it as the baseline)."""
    time = str(meta.get("time") or "")
    stamp = f"{meta.get('date')}-{time}" if re.fullmatch(r"\d{4}", time) else str(meta.get("date"))
    base = root / "outputs" / str(meta.get("project") or "unknown") / "audit" / f"{stamp}-{meta.get('mode')}{_slug(meta)}"
    return base.with_suffix(".md"), base.with_suffix(".json")


def _read_json(path: Path, default):
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8") or "null") or default
    except json.JSONDecodeError:
        return default


def _load_baseline(path: Path | None) -> list[Finding]:
    if path is None or not path.is_file():
        return []
    data = _read_json(path, {})
    rows = data.get("findings", []) if isinstance(data, dict) else data
    return [af.from_dict(d) for d in rows if isinstance(d, dict)]


def _latest_baseline(json_out: Path, meta: dict) -> Path | None:
    suffix = f"-{meta.get('mode')}{_slug(meta)}.json"
    candidates = sorted((p.name[: -len(suffix)], p) for p in json_out.parent.glob(f"*{suffix}")
                        if p != json_out and _STAMP.match(p.name[: -len(suffix)]))
    return candidates[-1][1] if candidates else None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="audit_report.py", description="Write the audit report from a run folder")
    ap.add_argument("--run", required=True)
    ap.add_argument("--root", default=str(Path(__file__).resolve().parents[1]))
    ap.add_argument("--baseline")
    a = ap.parse_args(argv)
    run, root = Path(a.run), Path(a.root)
    meta = _read_json(run / "meta.json", {})
    coverage = _read_json(run / "coverage.json", {})
    scanner = af.load_findings(run / "scanner-findings.json")
    lens = af.load_findings(run / "lens-findings.json")
    suppressed = [af.finalise(f) for f in af.load_findings(run / "suppressed.json")]

    # the skill files refuted / low-confidence entries under suppressed; enforce it here too
    lens_final = []
    for f in (af.finalise(x) for x in lens):
        exempt = f.kind == "suggestion" or f.verdict in ("advisory", "n/a")
        if not exempt and (f.verdict == "refuted" or f.confidence < KEEP_CONFIDENCE):
            suppressed.append(f)
        else:
            lens_final.append(f)
    lens = lens_final
    scanner_kept, unverified_scanner = [], []
    for f in (af.finalise(x) for x in scanner):
        if any(f.id == m.id or _same_spot(f, m) for m in suppressed):
            continue
        if f.verdict == "advisory" or any(f.id == m.id or _same_spot(f, m) for m in lens_final):
            scanner_kept.append(f)
        else:
            unverified_scanner.append(f)

    merged = merge(scanner_kept, lens)
    md_path, json_path = report_paths(root, meta)
    baseline_path = Path(a.baseline) if a.baseline else _latest_baseline(json_path, meta)
    in_scope = None
    if meta.get("mode") == "partial" and (run / "files.txt").is_file():
        in_scope = {ln.strip() for ln in (run / "files.txt").read_text(encoding="utf-8").splitlines() if ln.strip()}
    unchecked = {str(u.get("file")) for u in meta.get("unverified") or [] if isinstance(u, dict) and u.get("file")}
    unchecked |= {str(x) for x in meta.get("unchecked_files") or []}
    current, fixed = apply_baseline(merged, _load_baseline(baseline_path), in_scope, coverage, unchecked)

    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text(render(meta, current, suppressed, coverage, fixed, unverified_scanner), encoding="utf-8")
    json_path.write_text(json.dumps({
        "meta": meta, "coverage": coverage, "findings": [af.to_dict(f) for f in current],
        "fixed": [af.to_dict(f) for f in fixed], "suppressed": [af.to_dict(f) for f in suppressed],
        "unverified_scanner": [af.to_dict(f) for f in unverified_scanner],
        "baseline": str(baseline_path) if baseline_path else None}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(md_path.relative_to(root))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
