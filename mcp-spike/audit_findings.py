#!/usr/bin/env python3
"""Shared findings model for the audit skill: schema, stable fingerprint, computed severity, masking.

Severity is computed here, never by a model (model-rated severity tested as near-random). The
fingerprint leaves out the model-written title and the line number, so a re-run of the same audit
gives the same id even after code shifts. Every text field is masked before it is written.

"""

from __future__ import annotations

import hashlib
import json
import sys
from dataclasses import asdict, dataclass, field, fields, replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from usage_report import mask_secrets  # noqa: E402

KINDS = ("vulnerability", "weakness", "gap", "suggestion")
VERDICTS = ("proven", "plausible", "refuted", "advisory", "n/a")
SEVERITY_ORDER = ("Critical", "High", "Medium", "Low", "Info")


@dataclass
class Finding:
    kind: str
    category: str
    title: str
    file: str = ""
    line: int | None = None
    symbol: str = ""
    evidence: str = ""
    impact: str = "low"
    reachable_unauthenticated: bool | None = None
    sources: list[str] = field(default_factory=list)
    verdict: str = "plausible"
    confidence: int = 5
    rule: str = ""
    requirement: dict | None = None
    fix_hint: str = ""
    severity: str = ""
    status: str = ""
    id: str = ""


def normalise_path(path: str) -> str:
    p = (path or "").replace("\\", "/")
    while p.startswith("./"):
        p = p[2:]
    return p.lower()


def fingerprint(f: Finding) -> str:
    """sha1(kind|rule|normalised path|symbol), first 12 hex — title, line and the lens-chosen category never count."""
    claim = f.rule
    if not claim and f.kind == "gap":
        claim = " ".join(str((f.requirement or {}).get(k) or "") for k in ("source", "text")).lower().strip()
    if not claim and f.kind == "suggestion":
        claim = " ".join(f.title.lower().split())
    key = "|".join((f.kind, claim, normalise_path(f.file), f.symbol))
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]


def compute_severity(f: Finding) -> str:
    """Severity from kind, verdict, impact and reachability (spec table); '' for a refuted finding."""
    if f.verdict == "refuted":
        return ""
    if f.kind == "suggestion":
        return "Info"
    if f.verdict == "advisory":
        if f.impact == "high":
            return "Critical" if f.reachable_unauthenticated is True else "High"
        return "Medium" if f.impact == "medium" else "Low"
    proven = f.verdict == "proven"
    if f.impact == "high":
        if f.reachable_unauthenticated is True:
            return "Critical" if proven else "High"
        return "High" if proven else "Medium"
    if f.impact == "medium":
        return "Medium" if proven else "Low"
    return "Low" if proven else "Info"


def masked(f: Finding) -> Finding:
    """A copy with every string field (and requirement and sources) passed through the secret masker."""
    req = None
    if f.requirement is not None:
        req = {k: mask_secrets(v) if isinstance(v, str) else v for k, v in f.requirement.items()}
    texts = {name: mask_secrets(getattr(f, name)) for name in ("title", "evidence", "fix_hint", "symbol", "file",
                                                                  "rule", "category") if isinstance(getattr(f, name), str)}
    return replace(f, requirement=req, sources=[mask_secrets(s) if isinstance(s, str) else s for s in f.sources], **texts)


def finalise(f: Finding) -> Finding:
    """Masked, with id and severity set — the only form a finding is written in."""
    m = masked(f)
    kind = (m.kind or "").strip().lower()
    kind = {"suggestions": "suggestion", "expected-but-missing": "suggestion", "vulnerabilities": "vulnerability",
            "weaknesses": "weakness", "gaps": "gap"}.get(kind, kind)
    if kind not in KINDS:  # lenses sometimes invent kinds ("rule-violation"); never drop the finding
        kind = "weakness"
    impact = (m.impact or "").strip().lower()
    impact = "high" if impact == "critical" else impact if impact in ("high", "medium", "low") else "medium"
    verdict = (m.verdict or "").strip().lower()
    m = replace(m, kind=kind, impact=impact, verdict=verdict)
    return replace(m, id=fingerprint(m), severity=compute_severity(m))


_FIELDS = {fl.name for fl in fields(Finding)}


def to_dict(f: Finding) -> dict:
    return asdict(f)


def from_dict(d: dict) -> Finding:
    return Finding(**{k: v for k, v in d.items() if k in _FIELDS})


def load_findings(path: Path) -> list[Finding]:
    if not path.is_file():
        return []
    data = json.loads(path.read_text(encoding="utf-8") or "[]")
    return [from_dict(d) for d in data if isinstance(d, dict)]


def dump_findings(findings: list[Finding], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([to_dict(f) for f in findings], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
