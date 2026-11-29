"""Tests for mcp-spike/audit_scan.py — scope, base branch, scanner runner and parsers. Stdlib only.

Scanners are stubbed with tiny executables in a temp bin/ so nothing needs installing."""

import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mcp-spike"))

import audit_scan as s  # noqa: E402

SAMPLES = Path(__file__).resolve().parent / "fixtures" / "audit" / "samples"


def sample(name):
    return (SAMPLES / name).read_text(encoding="utf-8")


def git(repo, *args):
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


def make_stub(bin_dir: Path, name: str, out_flag: str | None, payload: str, exit_code: int = 0) -> Path:
    """An executable that records its argv and writes payload to the path after out_flag (or stdout)."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    p = bin_dir / name
    p.write_text(
        "#!/usr/bin/env python3\n"
        "import sys, json, pathlib\n"
        f"pathlib.Path({str(bin_dir / (name + '.argv'))!r}).write_text(json.dumps(sys.argv[1:]))\n"
        f"payload = {payload!r}\n"
        f"flag = {out_flag!r}\n"
        "if flag and flag in sys.argv:\n"
        "    pathlib.Path(sys.argv[sys.argv.index(flag) + 1]).write_text(payload)\n"
        "else:\n"
        "    sys.stdout.write(payload)\n"
        f"sys.exit({exit_code})\n", encoding="utf-8")
    p.chmod(p.stat().st_mode | stat.S_IEXEC)
    return p


class Tmp(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.addCleanup(self._t.cleanup)
        self.tmp = Path(self._t.name)

    def write(self, rel, text=""):
        p = self.tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p


class ScopeAndBase(Tmp):
    def test_detect_stacks(self):
        self.write("api/a.csproj", "<Project/>")
        self.write("app/pubspec.yaml", "name: app\ndependencies:\n  flutter:\n    sdk: flutter\n")
        self.write("web/package.json", json.dumps({"dependencies": {"react": "^18.0.0"}}))
        self.write("node_modules/x/package.json", "{}")
        self.assertEqual(s.detect_stacks(self.tmp), ["dotnet", "flutter", "node", "react"])

    def test_resolve_base_order(self):
        root = self.tmp / "root"
        repo = self.tmp / "repo"
        repo.mkdir()
        self.assertIsNone(s.resolve_base(repo, "proj", root, None))
        s.save_base(root, "proj", "from-settings")
        self.assertEqual(s.resolve_base(repo, "proj", root, None), "from-settings")
        (repo / "AUDIT.md").write_text("# Audit\nbase: from-audit-md\n", encoding="utf-8")
        self.assertEqual(s.resolve_base(repo, "proj", root, None), "from-audit-md")
        self.assertEqual(s.resolve_base(repo, "proj", root, "from-arg"), "from-arg")

    def test_partial_scope_uses_base_diff_uncommitted_and_untracked(self):
        repo = self.tmp / "r"
        repo.mkdir()
        git(repo, "init", "-q", "-b", "dev")
        git(repo, "config", "user.email", "t@example.com")
        git(repo, "config", "user.name", "t")
        (repo / "keep.cs").write_text("a", encoding="utf-8")
        (repo / "edit.cs").write_text("a", encoding="utf-8")
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", "base")
        git(repo, "checkout", "-qb", "feature")
        (repo / "committed.cs").write_text("b", encoding="utf-8")
        git(repo, "add", "committed.cs")
        git(repo, "commit", "-qm", "feature work")
        (repo / "edit.cs").write_text("changed", encoding="utf-8")
        (repo / "new.cs").write_text("untracked", encoding="utf-8")
        self.assertEqual(s.scope_files(repo, "partial", "dev"), ["committed.cs", "edit.cs", "new.cs"])
        self.assertEqual(s.scope_files(repo, "full", None), ["committed.cs", "edit.cs", "keep.cs", "new.cs"])

    def _feature_repo(self, top):
        top.mkdir(parents=True)
        git(top, "init", "-q", "-b", "dev")
        git(top, "config", "user.email", "t@example.com")
        git(top, "config", "user.name", "t")
        (top / "mono" / "api").mkdir(parents=True)
        (top / "mono" / "api" / "a.cs").write_text("a", encoding="utf-8")
        git(top, "add", "-A")
        git(top, "commit", "-qm", "base")
        git(top, "checkout", "-qb", "feature")
        (top / "mono" / "api" / "b.cs").write_text("b", encoding="utf-8")
        git(top, "add", "-A")
        git(top, "commit", "-qm", "work")

    def test_partial_scope_bad_base_is_an_error(self):
        top = self.tmp / "t"
        self._feature_repo(top)
        with self.assertRaises(ValueError):
            s.scope_files(top, "partial", "no-such-branch")

    def test_partial_scope_in_a_subfolder_is_relative_to_it(self):
        top = self.tmp / "t"
        self._feature_repo(top)
        self.assertEqual(s.scope_files(top / "mono" / "api", "partial", "dev"), ["b.cs"])

    def test_scope_cli_reports_bad_base(self):
        top = self.tmp / "t"
        self._feature_repo(top)
        out = io.StringIO()
        with redirect_stdout(out):
            code = s.main(["scope", "--repo", str(top), "--mode", "partial", "--base", "nope",
                           "--project", "p", "--root", str(self.tmp / "root")])
        self.assertEqual(code, 2)
        self.assertIn("error", json.loads(out.getvalue()))

    def test_full_scope_without_git_walks_files(self):
        self.write("src/a.cs", "x")
        self.write("node_modules/x.js", "x")
        self.write("bin/Debug/a.dll", "x")
        self.assertEqual(s.scope_files(self.tmp, "full", None), ["src/a.cs"])

    def test_scope_cli_needs_base(self):
        repo = self.tmp / "r"
        repo.mkdir()
        git(repo, "init", "-q", "-b", "main")
        out = io.StringIO()
        with redirect_stdout(out):
            code = s.main(["scope", "--repo", str(repo), "--mode", "partial", "--project", "p", "--root", str(self.tmp / "root")])
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(out.getvalue())["needs_base"])


class Parsers(unittest.TestCase):
    def test_each_parser_maps_sample(self):
        g = s.parse_gitleaks(json.loads(sample("gitleaks.json")))
        self.assertEqual([(x.kind, x.category, x.rule, x.impact, x.verdict, x.line) for x in g],
                         [("vulnerability", "secrets", "generic-api-key", "high", "plausible", 4)])
        self.assertIn("value masked", g[0].evidence)
        o = s.parse_osv(json.loads(sample("osv.json")))
        self.assertEqual([(x.category, x.rule, x.symbol, x.impact, x.verdict, x.line) for x in o],
                         [("dependency-cve", "GHSA-35jh-r3h4-6jhm", "lodash", "high", "advisory", None),
                          ("dependency-cve", "GHSA-vh95-rmgr-6w4m", "minimist", "medium", "advisory", None)])
        sg = s.parse_semgrep(json.loads(sample("semgrep.json")))
        self.assertEqual([(x.kind, x.rule, x.impact, x.line) for x in sg],
                         [("vulnerability", "csharp.lang.security.sqli.csharp-sqli", "high", 22),
                          ("weakness", "typescript.react.best-practice.react-props-in-state", "low", 5)])
        self.assertNotIn("SELECT", sg[0].evidence)  # extra.lines (code) is never copied
        d = s.parse_dotnet_vulnerable(json.loads(sample("dotnet-vulnerable.json")), "src/Api/Api.csproj")
        self.assertEqual([(x.symbol, x.rule, x.impact, x.verdict) for x in d],
                         [("System.Text.Json", "GHSA-hh2w-p6rv-4g7w", "high", "advisory"),
                          ("System.Net.Http", "GHSA-7jgj-8wvc-jh57", "medium", "advisory")])
        n = s.parse_npm_audit(json.loads(sample("npm-audit.json")), "web/package-lock.json")
        self.assertEqual([(x.symbol, x.rule, x.impact) for x in n],
                         [("lodash", "GHSA-p6mc-m468-83gw", "high"), ("parent-pkg", "npm:parent-pkg", "high")])
        da = s.parse_dart_analyze(sample("dart-analyze.txt"))
        self.assertEqual([(x.rule, x.impact, x.line) for x in da],
                         [("UNDEFINED_IDENTIFIER", "medium", 10), ("DEAD_CODE", "low", 44)])
        for x in g + o + sg + d + n + da:
            self.assertEqual(x.id, s.af.fingerprint(x))
            self.assertTrue(x.severity)

    def test_parsers_mask_secret_text(self):
        sem = {"results": [{"check_id": "x.y", "path": "a.cs", "start": {"line": 1}, "extra": {
            "message": "hardcoded password=CANARY123 found", "severity": "ERROR", "metadata": {"category": "security"}}}]}
        osv = {"results": [{"source": {"path": "p.lock"}, "packages": [{"package": {"name": "n", "version": "1"},
               "vulnerabilities": [{"id": "X-1", "summary": "leaks token=CANARY123"}]}]}]}
        for finding in s.parse_semgrep(sem) + s.parse_osv(osv):
            for value in s.af.to_dict(finding).values():
                self.assertNotIn("CANARY123", str(value))


class Runner(Tmp):
    def setUp(self):
        super().setUp()
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        self.out = self.tmp / "run"
        self.bin = self.tmp / "bin"

    def which_for(self, *names):
        avail = {n: str(self.bin / n) for n in names}
        return lambda name: avail.get(name)

    def test_missing_tools_reported(self):
        cov = s.run_scanners(self.repo, ["a.cs"], self.out, offline=False, which=lambda name: None)
        self.assertTrue(cov)
        self.assertTrue(all(v["status"] in ("missing", "skipped") for v in cov.values()), cov)
        self.assertEqual(cov["gitleaks"]["status"], "missing")
        self.assertEqual(json.loads((self.out / "scanner-findings.json").read_text()), [])
        self.assertTrue((self.out / "coverage.json").is_file())

    def test_exit_code_one_with_findings_is_ran(self):
        make_stub(self.bin, "osv-scanner", "--output-file", sample("osv.json"), exit_code=1)
        cov = s.run_scanners(self.repo, "all", self.out, offline=False, which=self.which_for("osv-scanner"))
        self.assertEqual(cov["osv-scanner"]["status"], "ran")
        self.assertGreater(cov["osv-scanner"]["findings"], 0)

    def test_malformed_output_marks_failed_and_continues(self):
        make_stub(self.bin, "semgrep", "--output", "{bad")
        make_stub(self.bin, "gitleaks", "--report-path", sample("gitleaks.json"), exit_code=1)
        cov = s.run_scanners(self.repo, "all", self.out, offline=False, which=self.which_for("semgrep", "gitleaks"))
        self.assertEqual(cov["semgrep"]["status"], "failed")
        self.assertEqual(cov["gitleaks"]["status"], "ran")
        found = json.loads((self.out / "scanner-findings.json").read_text())
        self.assertTrue(any(f["category"] == "secrets" for f in found))

    def test_offline_skips_npm_and_semgrep_without_rules(self):
        (self.repo / "package-lock.json").write_text("{}", encoding="utf-8")
        make_stub(self.bin, "osv-scanner", "--output-file", sample("osv.json"))
        make_stub(self.bin, "semgrep", "--output", sample("semgrep.json"))
        make_stub(self.bin, "npm", None, sample("npm-audit.json"))
        cov = s.run_scanners(self.repo, "all", self.out, offline=True,
                             which=self.which_for("osv-scanner", "semgrep", "npm"))
        self.assertEqual(cov["npm-audit"]["status"], "skipped")
        self.assertEqual(cov["semgrep"]["status"], "skipped")
        argv = json.loads((self.bin / "osv-scanner.argv").read_text())
        self.assertIn("--offline-vulnerabilities", argv)

    def test_dotnet_needs_assets_and_dart_skips_plugins(self):
        (self.repo / "Api.csproj").write_text("<Project/>", encoding="utf-8")
        (self.repo / "app").mkdir()
        (self.repo / "app" / "pubspec.yaml").write_text("name: app\n", encoding="utf-8")
        (self.repo / "app" / "analysis_options.yaml").write_text("analyzer:\n  plugins:\n    - custom_lint\n",
                                                                 encoding="utf-8")
        make_stub(self.bin, "dotnet", None, sample("dotnet-vulnerable.json"))
        make_stub(self.bin, "dart", None, sample("dart-analyze.txt"))
        cov = s.run_scanners(self.repo, "all", self.out, offline=False, which=self.which_for("dotnet", "dart"))
        self.assertEqual(cov["dotnet-vulnerable"]["status"], "skipped")
        self.assertIn("restore", cov["dotnet-vulnerable"]["detail"])
        self.assertEqual(cov["dart-analyze"]["status"], "skipped")
        self.assertIn("plugin", cov["dart-analyze"]["detail"])

    def test_dotnet_runs_when_assets_exist(self):
        (self.repo / "Api.csproj").write_text("<Project/>", encoding="utf-8")
        (self.repo / "obj").mkdir()
        (self.repo / "obj" / "project.assets.json").write_text("{}", encoding="utf-8")
        make_stub(self.bin, "dotnet", None, sample("dotnet-vulnerable.json"))
        cov = s.run_scanners(self.repo, "all", self.out, offline=False, which=self.which_for("dotnet"))
        self.assertEqual(cov["dotnet-vulnerable"]["status"], "ran")
        self.assertEqual(cov["dotnet-vulnerable"]["findings"], 2)

    def test_relative_out_dir_still_finds_reports(self):
        make_stub(self.bin, "gitleaks", "--report-path", sample("gitleaks.json"), exit_code=1)
        old = os.getcwd()
        os.chdir(self.tmp)
        try:
            cov = s.run_scanners(self.repo, "all", Path("run-relative"), offline=False, which=self.which_for("gitleaks"))
        finally:
            os.chdir(old)
        self.assertEqual(cov["gitleaks"]["status"], "ran")
        self.assertEqual(cov["gitleaks"]["findings"], 1)

    def test_two_hits_of_one_rule_in_one_file_stay_two(self):
        src = self.repo / "src" / "Repo.cs"
        src.parent.mkdir(parents=True)
        src.write_text("\n".join(f"line {i}" for i in range(1, 60)), encoding="utf-8")
        payload = json.dumps({"results": [
            {"check_id": "sqli", "path": "src/Repo.cs", "start": {"line": n}, "extra": {"message": "sql", "severity": "ERROR",
                                                                                    "metadata": {"cwe": ["CWE-89"]}}}
            for n in (10, 50)]})
        make_stub(self.bin, "semgrep", "--output", payload)
        s.run_scanners(self.repo, "all", self.out, offline=False, which=self.which_for("semgrep"))
        found = json.loads((self.out / "scanner-findings.json").read_text())
        self.assertEqual(len({f["id"] for f in found}), 2)
        # the id follows the line's text, not its number
        src.write_text("inserted\n" + src.read_text(encoding="utf-8"), encoding="utf-8")
        payload2 = payload.replace('"line": 10', '"line": 11').replace('"line": 50', '"line": 51')
        make_stub(self.bin, "semgrep", "--output", payload2)
        s.run_scanners(self.repo, "all", self.out, offline=False, which=self.which_for("semgrep"))
        again = json.loads((self.out / "scanner-findings.json").read_text())
        self.assertEqual({f["id"] for f in found}, {f["id"] for f in again})

    def test_line_key_does_not_depend_on_the_secret_value(self):
        a, b = self.repo / "a.json", self.repo / "b.json"
        a.write_text('{\n  "Password": "hunter2"\n}', encoding="utf-8")
        b.write_text('{\n  "Password": "letmein9"\n}', encoding="utf-8")
        self.assertEqual(s._line_key(self.repo, "a.json", 2), s._line_key(self.repo, "b.json", 2))

    def test_full_mode_drops_hits_in_excluded_dirs(self):
        data = json.loads(sample("gitleaks.json"))
        data.append(dict(data[0], File="src/Api/bin/Debug/appsettings.json"))
        make_stub(self.bin, "gitleaks", "--report-path", json.dumps(data), exit_code=1)
        cov = s.run_scanners(self.repo, "all", self.out, offline=False, which=self.which_for("gitleaks"))
        found = json.loads((self.out / "scanner-findings.json").read_text())
        self.assertEqual([f["file"] for f in found], ["src/Api/appsettings.json"])
        self.assertEqual(cov["gitleaks"]["findings"], 1)

    def test_partial_scope_filters_findings_to_scope(self):
        make_stub(self.bin, "gitleaks", "--report-path", sample("gitleaks.json"), exit_code=1)
        cov = s.run_scanners(self.repo, ["src/Other.cs"], self.out, offline=False, which=self.which_for("gitleaks"))
        self.assertEqual(cov["gitleaks"]["findings"], 0)


if __name__ == "__main__":
    unittest.main()
