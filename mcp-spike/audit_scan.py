#!/usr/bin/env python3
"""Audit scope, base branch and scanner lane for the audit skill.

Runs only scanners that are installed, never runs anything from the audited repo (the two allowed
toolchain reads are guarded: `dotnet list package` needs an existing restore, `dart analyze` is
skipped when analyzer plugins are enabled), and normalises every tool's output into findings.

Usage:
    python3 mcp-spike/audit_scan.py scope --repo R --mode full|partial [--base B] [--project P] [--files-out F]
    python3 mcp-spike/audit_scan.py set-base --project P --base B
    python3 mcp-spike/audit_scan.py scan --repo R --files FILE|all --out DIR [--offline]
    python3 mcp-spike/audit_scan.py fetch-offline --repo R

"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_findings as af  # noqa: E402
from usage_report import mask_secrets  # noqa: E402
from audit_findings import Finding  # noqa: E402

EXCLUDED_DIRS = {".git", "node_modules", "bin", "obj", "build", ".dart_tool", "dist", ".superpowers", ".venv"}
TIMEOUT = 600
TOOLS = ("gitleaks", "osv-scanner", "semgrep", "dotnet-vulnerable", "npm-audit", "dart-analyze")


# --- filesystem and git ----------------------------------------------------------------------


def _walk(root: Path):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in EXCLUDED_DIRS]
        for name in filenames:
            yield Path(dirpath) / name


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True)


def _is_git(repo: Path) -> bool:
    return _git(repo, "rev-parse", "--is-inside-work-tree").returncode == 0


def _lines(cp: subprocess.CompletedProcess) -> list[str]:
    return [ln.strip() for ln in cp.stdout.splitlines() if ln.strip()] if cp.returncode == 0 else []


def _line_key(repo: Path, rel: str, line: int) -> str:
    """A stable per-hit symbol for a scanner hit with no symbol: a short hash of the line's text, so two hits
    of one rule in one file stay apart and a hit keeps its id when lines above it move. Only reads the file."""
    try:
        text = (repo / rel).read_text(encoding="utf-8", errors="replace").splitlines()[line - 1]
    except (OSError, IndexError, ValueError):
        return f"L{line}"
    # mask first: a short hash of a line holding a weak password could be brute-forced back to it
    return "L:" + hashlib.sha1(" ".join(mask_secrets(text).split()).encode("utf-8")).hexdigest()[:8]


def detect_stacks(repo: Path) -> list[str]:
    stacks: set[str] = set()
    for p in _walk(repo):
        if p.suffix in (".csproj", ".sln"):
            stacks.add("dotnet")
        elif p.name == "pubspec.yaml":
            stacks.add("flutter")
        elif p.name == "package.json":
            stacks.add("node")
            try:
                data = json.loads(p.read_text(encoding="utf-8") or "{}")
            except (json.JSONDecodeError, OSError):
                data = {}
            deps = {**(data.get("dependencies") or {}), **(data.get("devDependencies") or {})}
            if "react" in deps:
                stacks.add("react")
    return sorted(stacks)


def audit_md_settings(repo: Path) -> dict:
    """`base:` and `offline:` from an AUDIT.md at the repo root."""
    path = repo / "AUDIT.md"
    out: dict = {}
    if not path.is_file():
        return out
    text = path.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"^\s*[-*]?\s*base:\s*(\S+)", text, re.M | re.I)
    if m:
        out["base"] = m.group(1).strip("`'\"")
    m = re.search(r"^\s*[-*]?\s*offline:\s*(\S+)", text, re.M | re.I)
    if m:
        out["offline"] = m.group(1).strip("`'\"").lower() in ("true", "yes", "1")
    return out


def _settings_path(root: Path, project: str) -> Path:
    return root / "outputs" / project / "audit" / "settings.json"


def save_base(root: Path, project: str, base: str) -> Path:
    path = _settings_path(root, project)
    data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    data["base"] = base
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return path


def resolve_base(repo: Path, project: str, root: Path, arg: str | None) -> str | None:
    """arg → AUDIT.md base: → outputs/<project>/audit/settings.json → None."""
    if arg:
        return arg
    from_md = audit_md_settings(repo).get("base")
    if from_md:
        return from_md
    path = _settings_path(root, project)
    if path.is_file():
        try:
            return json.loads(path.read_text(encoding="utf-8")).get("base") or None
        except json.JSONDecodeError:
            return None
    return None


def scope_files(repo: Path, mode: str, base: str | None) -> list[str]:
    """Repo-relative files in scope: full = tracked + untracked-not-ignored (or a walk outside git);
    partial = changed since base + uncommitted + untracked."""
    if mode == "full":
        if _is_git(repo):
            files = set(_lines(_git(repo, "ls-files"))) | set(_lines(_git(repo, "ls-files", "--others", "--exclude-standard")))
        else:
            files = {p.relative_to(repo).as_posix() for p in _walk(repo)}
    else:
        if not _is_git(repo) or not base:
            return []
        if _git(repo, "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}").returncode != 0:
            raise ValueError(f"base {base!r} does not resolve to a commit in {repo} (try origin/{base}?)")
        files = set()
        for args in (("diff", "--name-only", "--relative", f"{base}...HEAD"), ("diff", "--name-only", "--relative"),
                     ("diff", "--name-only", "--relative", "--cached"), ("ls-files", "--others", "--exclude-standard")):
            cp = _git(repo, *args)
            if cp.returncode != 0:
                raise ValueError(f"git {' '.join(args)} failed: {(cp.stderr or '').strip()[:200]}")
            files |= set(_lines(cp))
    keep = []
    for f in files:
        parts = Path(f).parts
        if any(part in EXCLUDED_DIRS for part in parts):
            continue
        if (repo / f).is_file():
            keep.append(f)
    return sorted(keep)


# --- parsers ---------------------------------------------------------------------------------


def _impact_from_label(label: str) -> str:
    label = (label or "").strip().lower()
    if label in ("critical", "high", "error"):
        return "high"
    if label in ("moderate", "medium", "warning"):
        return "medium"
    return "low"


def _ghsa(url: str) -> str:
    tail = (url or "").rstrip("/").rsplit("/", 1)[-1]
    return tail


def parse_gitleaks(data: list) -> list[Finding]:
    out = []
    for item in data or []:
        if not isinstance(item, dict):
            continue
        rule = str(item.get("RuleID") or "secret")
        out.append(af.finalise(Finding(
            kind="vulnerability", category="secrets", title=f"Secret in source: {item.get('Description') or rule}",
            file=str(item.get("File") or ""), line=item.get("StartLine"), evidence=f"{rule} secret (value masked)",
            impact="high", verdict="plausible", rule=rule, sources=[f"gitleaks:{rule}"],
            fix_hint="Move the value to a secret store or environment variable, then rotate it")))
    return out


def _osv_impact(vuln: dict, groups: list) -> str:
    vid = vuln.get("id")
    for g in groups or []:
        if vid in (g.get("ids") or []):
            try:
                score = float(g.get("max_severity") or "")
            except ValueError:
                break
            return "high" if score >= 7 else "medium" if score >= 4 else "low"
    label = ((vuln.get("database_specific") or {}).get("severity") or "")
    return _impact_from_label(label) if label else "medium"


def parse_osv(data: dict) -> list[Finding]:
    out = []
    for result in (data or {}).get("results") or []:
        src = str(((result.get("source") or {}).get("path")) or "")
        for pkg in result.get("packages") or []:
            meta = pkg.get("package") or {}
            name, version = str(meta.get("name") or "?"), str(meta.get("version") or "?")
            for vuln in pkg.get("vulnerabilities") or []:
                vid = str(vuln.get("id") or "?")
                out.append(af.finalise(Finding(
                    kind="vulnerability", category="dependency-cve", title=f"{name} {version}: {vid}",
                    file=src, line=None, symbol=name,
                    evidence=f"{name} {version}: {vid} {vuln.get('summary') or ''}".strip(),
                    impact=_osv_impact(vuln, pkg.get("groups")), verdict="advisory", rule=vid,
                    sources=[f"osv:{vid}"], fix_hint=f"Upgrade {name} past the fixed version")))
    return out


def parse_semgrep(data: dict) -> list[Finding]:
    out = []
    for r in (data or {}).get("results") or []:
        extra = r.get("extra") or {}
        meta = extra.get("metadata") or {}
        security = bool(meta.get("cwe")) or str(meta.get("category") or "").lower() == "security"
        rule = str(r.get("check_id") or "semgrep")
        message = str(extra.get("message") or rule)
        out.append(af.finalise(Finding(
            kind="vulnerability" if security else "weakness",
            category="security" if security else str(meta.get("category") or "semgrep"),
            title=message[:120], file=str(r.get("path") or ""), line=(r.get("start") or {}).get("line"),
            evidence=message, impact=_impact_from_label(str(extra.get("severity") or "")), verdict="plausible",
            rule=rule, sources=[f"semgrep:{rule}"])))
    return out


def parse_dotnet_vulnerable(data: dict, project_file: str) -> list[Finding]:
    out, seen = [], set()
    for project in (data or {}).get("projects") or []:
        for fw in project.get("frameworks") or []:
            for pkg in (fw.get("topLevelPackages") or []) + (fw.get("transitivePackages") or []):
                for v in pkg.get("vulnerabilities") or []:
                    name, rule = str(pkg.get("id") or "?"), _ghsa(str(v.get("advisoryurl") or ""))
                    if (name, rule) in seen:
                        continue
                    seen.add((name, rule))
                    version = pkg.get("resolvedVersion") or pkg.get("requestedVersion") or "?"
                    out.append(af.finalise(Finding(
                        kind="vulnerability", category="dependency-cve", title=f"{name} {version}: {rule}",
                        file=project_file, line=None, symbol=name,
                        evidence=f"{name} {version}: {v.get('advisoryurl') or rule}",
                        impact=_impact_from_label(str(v.get("severity") or "")), verdict="advisory", rule=rule,
                        sources=[f"dotnet:{rule}"], fix_hint=f"Upgrade {name} past the fixed version")))
    return out


def parse_npm_audit(data: dict, lockfile: str) -> list[Finding]:
    out = []
    for name, v in ((data or {}).get("vulnerabilities") or {}).items():
        vias = v.get("via") or []
        advisories = [x for x in vias if isinstance(x, dict)]
        for adv in advisories:
            rule = _ghsa(str(adv.get("url") or "")) or f"npm:{adv.get('source')}"
            out.append(af.finalise(Finding(
                kind="vulnerability", category="dependency-cve", title=f"{name}: {adv.get('title') or rule}",
                file=lockfile, line=None, symbol=name, evidence=f"{name} {adv.get('range') or ''}: {adv.get('title') or rule}",
                impact=_impact_from_label(str(adv.get("severity") or v.get("severity") or "")), verdict="advisory",
                rule=rule, sources=[f"npm-audit:{rule}"], fix_hint=f"Upgrade {name}")))
        if not advisories:
            names = ", ".join(str(x) for x in vias)
            out.append(af.finalise(Finding(
                kind="vulnerability", category="dependency-cve", title=f"{name} depends on vulnerable {names}",
                file=lockfile, line=None, symbol=name, evidence=f"{name} depends on vulnerable {names}",
                impact=_impact_from_label(str(v.get("severity") or "")), verdict="advisory", rule=f"npm:{name}",
                sources=[f"npm-audit:{name}"], fix_hint=f"Upgrade {name} or its vulnerable dependency")))
    return out


def parse_dart_analyze(text: str) -> list[Finding]:
    out = []
    for line in (text or "").splitlines():
        parts = line.split("|")
        if len(parts) < 8 or parts[0] not in ("ERROR", "WARNING"):
            continue
        try:
            lineno = int(parts[4])
        except ValueError:
            lineno = None
        message = "|".join(parts[7:])
        out.append(af.finalise(Finding(
            kind="weakness", category="analyzer", title=message[:120], file=parts[3], line=lineno,
            evidence=message, impact="medium" if parts[0] == "ERROR" else "low", verdict="plausible",
            rule=parts[2], sources=[f"dart-analyze:{parts[2]}"])))
    return out


# --- runner ----------------------------------------------------------------------------------


def _run(cmd: list[str], cwd: Path) -> tuple[str, subprocess.CompletedProcess | None]:
    try:
        cp = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=TIMEOUT)
        return "done", cp
    except subprocess.TimeoutExpired:
        return "timeout", None
    except OSError as exc:
        return f"error: {exc}", None


def _cov(status: str, detail: str = "", findings: int = 0) -> dict:
    return {"status": status, "detail": detail, "findings": findings}


def _rel(repo: Path, path: str) -> str:
    if not path:
        return path
    p = Path(path)
    if p.is_absolute():
        try:
            return p.resolve().relative_to(repo.resolve()).as_posix()
        except ValueError:
            return path
    return p.as_posix()


def _dirs_with(repo: Path, name: str) -> list[Path]:
    return sorted({p.parent for p in _walk(repo) if p.name == name})


def run_scanners(repo: Path, files, out: Path, offline: bool, which=shutil.which,
                 offline_rules: Path | None = None) -> dict:
    """Run every installed scanner over the repo; write scanner-findings.json and coverage.json."""
    repo, out = Path(repo).resolve(), Path(out).resolve()  # tools run with cwd=repo: report paths must be absolute
    out.mkdir(parents=True, exist_ok=True)
    stacks = detect_stacks(repo)
    coverage: dict[str, dict] = {}
    findings: list[Finding] = []

    def file_tool(key: str, exe: str, cmd: list[str], report: Path, parser, ok_codes=(0, 1)):
        path = which(exe)
        if not path:
            coverage[key] = _cov("missing", f"{exe} not installed")
            return
        state, cp = _run([path, *cmd], repo)
        if state != "done":
            coverage[key] = _cov("timeout" if state == "timeout" else "failed", state)
            return
        if cp.returncode == 128 and key == "osv-scanner":
            coverage[key] = _cov("ran", "no package sources found")
            return
        if cp.returncode not in ok_codes or not report.is_file():
            coverage[key] = _cov("failed", f"exit {cp.returncode}")
            return
        try:
            got = parser(json.loads(report.read_text(encoding="utf-8") or "null"))
        except (json.JSONDecodeError, AttributeError, TypeError) as exc:
            coverage[key] = _cov("failed", f"unreadable output ({type(exc).__name__})")
            return
        findings.extend(got)
        coverage[key] = _cov("ran", "", len(got))

    file_tool("gitleaks", "gitleaks",
              ["dir", str(repo), "--report-format", "json", "--report-path", str(out / "gitleaks.json"), "--redact", "--no-banner"],
              out / "gitleaks.json", parse_gitleaks)

    osv_cmd = ["scan", "source", "-r", str(repo), "--format", "json", "--output-file", str(out / "osv.json")]
    if offline:
        osv_cmd.append("--offline-vulnerabilities")
    file_tool("osv-scanner", "osv-scanner", osv_cmd, out / "osv.json", parse_osv)

    if offline and not (offline_rules and offline_rules.is_dir()):
        coverage["semgrep"] = _cov("skipped", "offline and no cached rules")
    else:
        if offline_rules and offline and offline_rules.is_dir():
            configs = ["--config", str(offline_rules)]
        else:
            configs = ["--config", "p/secrets", "--config", "p/owasp-top-ten"]
            if "dotnet" in stacks:
                configs += ["--config", "p/csharp"]
            if "node" in stacks or "react" in stacks:
                configs += ["--config", "p/typescript", "--config", "p/react"]
        targets = ["."] if files == "all" else [f for f in files if (repo / f).is_file()]
        if not targets:
            coverage["semgrep"] = _cov("skipped", "no files in scope")
        else:
            file_tool("semgrep", "semgrep",
                      ["scan", "--metrics=off", "--quiet", "--json", "--output", str(out / "semgrep.json"), *configs, *targets],
                      out / "semgrep.json", parse_semgrep)

    def stdout_tool(key: str, exe: str, units: list[tuple[Path, list[str], str]], parser_for, ok_codes, none_detail: str,
                    skipped_detail: str = ""):
        if not units:
            coverage[key] = _cov("skipped", skipped_detail or none_detail)
            return
        path = which(exe)
        if not path:
            coverage[key] = _cov("missing", f"{exe} not installed")
            return
        ran, failed, count = 0, [], 0
        for cwd, cmd, label in units:
            state, cp = _run([path, *cmd], cwd)
            if state != "done" or cp.returncode not in ok_codes:
                failed.append(label)
                continue
            try:
                got = parser_for(cp, label)
            except (json.JSONDecodeError, AttributeError, TypeError):
                failed.append(label)
                continue
            findings.extend(got)
            count += len(got)
            ran += 1
        detail = f"failed: {', '.join(failed)}" if failed else ""
        coverage[key] = _cov("ran" if ran else "failed", detail, count)

    csprojs = sorted(p for p in _walk(repo) if p.suffix == ".csproj")
    restored = [p for p in csprojs if (p.parent / "obj" / "project.assets.json").is_file()]
    if csprojs and not restored:
        coverage["dotnet-vulnerable"] = _cov("skipped", "no restore found (obj/project.assets.json); run dotnet restore first")
    else:
        stdout_tool("dotnet-vulnerable", "dotnet",
                    [(p.parent, ["list", str(p), "package", "--vulnerable", "--include-transitive", "--format", "json"],
                      _rel(repo, str(p))) for p in restored],
                    lambda cp, label: parse_dotnet_vulnerable(json.loads(cp.stdout or "{}"), label), (0,),
                    "no .NET projects")

    lock_dirs = _dirs_with(repo, "package-lock.json")
    if offline and lock_dirs:
        coverage["npm-audit"] = _cov("skipped", "offline: npm audit needs the network")
    else:
        stdout_tool("npm-audit", "npm",
                    [(d, ["audit", "--omit=dev", "--json"], _rel(repo, str(d / "package-lock.json"))) for d in lock_dirs],
                    lambda cp, label: parse_npm_audit(json.loads(cp.stdout or "{}"), label), (0, 1), "no package-lock.json")

    dart_units, plugin_dirs = [], []
    for d in _dirs_with(repo, "pubspec.yaml"):
        opts = d / "analysis_options.yaml"
        if opts.is_file() and re.search(r"^\s*plugins\s*:", opts.read_text(encoding="utf-8", errors="replace"), re.M):
            plugin_dirs.append(_rel(repo, str(d)) or ".")
            continue
        dart_units.append((d, ["analyze", "--format=machine"], _rel(repo, str(d)) or "."))
    stdout_tool("dart-analyze", "dart", dart_units,
                lambda cp, label: parse_dart_analyze((cp.stdout or "") + "\n" + (cp.stderr or "")), (0, 1, 2, 3),
                "no Dart packages",
                skipped_detail=f"analyzer plugins enabled in {', '.join(plugin_dirs)} (they run third-party code)" if plugin_dirs else "")

    for f in findings:
        f.file = _rel(repo, f.file)
        if not f.symbol and f.line:
            f.symbol = _line_key(repo, f.file, f.line)
    # never report build output, dependencies or old run folders, even in full mode
    findings = [f for f in findings if not any(part in EXCLUDED_DIRS for part in Path(f.file).parts)]
    if files == "all":
        for key in coverage:
            coverage[key]["findings"] = sum(1 for f in findings if any(src.split(":")[0] in key for src in f.sources))
    else:
        scope = {af.normalise_path(x) for x in files}
        findings = [f for f in findings if af.normalise_path(f.file) in scope]
        for key in coverage:
            coverage[key]["findings"] = sum(1 for f in findings if any(src.split(":")[0] in key for src in f.sources))
    findings = [af.finalise(f) for f in findings]
    af.dump_findings(findings, out / "scanner-findings.json")
    (out / "coverage.json").write_text(json.dumps(coverage, indent=2) + "\n", encoding="utf-8")
    return coverage


# --- cli -------------------------------------------------------------------------------------


def _suggested_bases(root: Path, repo: Path) -> list[str]:
    out = []
    for p in sorted((root / "outputs").glob("*/audit/settings.json")):
        try:
            base = json.loads(p.read_text(encoding="utf-8")).get("base")
        except (json.JSONDecodeError, OSError):
            continue
        if base and base not in out and _git(repo, "rev-parse", "--verify", "--quiet", base).returncode == 0:
            out.append(base)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="audit_scan.py", description="Audit scope and scanner lane")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sc = sub.add_parser("scope")
    sc.add_argument("--repo", required=True)
    sc.add_argument("--mode", choices=("full", "partial"), required=True)
    sc.add_argument("--base")
    sc.add_argument("--project")
    sc.add_argument("--root", default=str(Path(__file__).resolve().parents[1]))
    sc.add_argument("--files-out")
    sb = sub.add_parser("set-base")
    sb.add_argument("--project", required=True)
    sb.add_argument("--base", required=True)
    sb.add_argument("--root", default=str(Path(__file__).resolve().parents[1]))
    sn = sub.add_parser("scan")
    sn.add_argument("--repo", required=True)
    sn.add_argument("--files", required=True, help="a file listing repo-relative paths, or 'all'")
    sn.add_argument("--out", required=True)
    sn.add_argument("--offline", action="store_true")
    sn.add_argument("--root", default=str(Path(__file__).resolve().parents[1]))
    fo = sub.add_parser("fetch-offline")
    fo.add_argument("--repo", required=True)
    a = ap.parse_args(argv)

    if a.cmd == "scope":
        repo = Path(a.repo).resolve()
        project = a.project or repo.name
        base = resolve_base(repo, project, Path(a.root), a.base) if a.mode == "partial" else None
        if a.mode == "partial" and not base:
            print(json.dumps({"needs_base": True, "suggested": _suggested_bases(Path(a.root), repo)}))
            return 0
        try:
            files = scope_files(repo, a.mode, base)
        except ValueError as e:
            print(json.dumps({"error": str(e), "base": base}))
            return 2
        result = {"mode": a.mode, "base": base, "stacks": detect_stacks(repo), "project": project,
                  "offline": audit_md_settings(repo).get("offline", False)}
        if a.files_out:
            Path(a.files_out).write_text("\n".join(files) + "\n", encoding="utf-8")
            result.update(files_count=len(files), files_path=a.files_out)
        else:
            result["files"] = files
        print(json.dumps(result))
    elif a.cmd == "set-base":
        print(save_base(Path(a.root), a.project, a.base))
    elif a.cmd == "scan":
        repo = Path(a.repo).resolve()
        files = "all" if a.files == "all" else [ln.strip() for ln in Path(a.files).read_text(encoding="utf-8").splitlines() if ln.strip()]
        cov = run_scanners(repo, files, Path(a.out), a.offline,
                           offline_rules=Path(a.root) / "outputs" / "audit" / "semgrep-rules")
        for tool, c in cov.items():
            print(f"{tool}: {c['status']} ({c['findings']} findings){' — ' + c['detail'] if c['detail'] else ''}")
    elif a.cmd == "fetch-offline":
        exe = shutil.which("osv-scanner")
        if not exe:
            print("osv-scanner not installed")
            return 0
        state, cp = _run([exe, "scan", "source", "-r", a.repo, "--offline-vulnerabilities", "--download-offline-databases",
                          "--format", "json"], Path(a.repo))
        print("offline databases downloaded" if state == "done" and cp.returncode in (0, 1, 128) else f"warning: {state}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
