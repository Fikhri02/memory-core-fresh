"""Tests for mcp-spike/audit_report.py — merge, dedupe, baseline and report rendering. Stdlib only."""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mcp-spike"))

import audit_findings as af  # noqa: E402
import audit_report as r  # noqa: E402


def vuln(**kw):
    base = dict(kind="vulnerability", category="authz", title="Cancel has no [Authorize]", file="src/Orders.cs",
                line=20, symbol="Orders.Cancel", impact="high", verdict="proven", rule="missing-authorize",
                sources=["lens:security"], evidence="action is public", confidence=8)
    base.update(kw)
    return af.Finding(**base)


META = {"project": "demo", "repo": "/x/demo", "mode": "full", "slug": "", "date": "2026-11-29", "base": None,
        "files_in_scope": 12, "entry_points": 3, "network": "online", "unverified": [], "not_covered": []}
COVERAGE = {"gitleaks": {"status": "ran", "detail": "", "findings": 1},
            "semgrep": {"status": "missing", "detail": "semgrep not installed", "findings": 0}}


class Merge(unittest.TestCase):
    def test_merge_folds_scanner_into_lens_finding(self):
        scanner = vuln(verdict="plausible", sources=["semgrep:x"], title="scanner says")
        lens = vuln(verdict="proven", sources=["lens:security"])
        merged = r.merge([af.finalise(scanner)], [lens])
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0].verdict, "proven")
        self.assertEqual(sorted(merged[0].sources), ["lens:security", "semgrep:x"])

    def test_merge_nearby_lines_same_category(self):
        a, b = vuln(line=10, rule="r1", symbol="A"), vuln(line=12, rule="r2", symbol="B")
        self.assertEqual(len(r.merge([], [a, b])), 1)
        c = vuln(line=30, rule="r3", symbol="C")
        self.assertEqual(len(r.merge([], [a, c])), 2)

    def test_merge_never_joins_distinct_gaps_or_suggestions_by_proximity(self):
        g1 = vuln(kind="gap", category="requirement", rule="REQ-1", symbol="", line=26,
                  requirement={"source": "s.md", "text": "staff only", "status": "partial"})
        g2 = vuln(kind="gap", category="requirement", rule="REQ-2", symbol="", line=27,
                  requirement={"source": "s.md", "text": "audit log", "status": "missing"})
        s1 = vuln(kind="suggestion", category="capability", rule="list", symbol="", line=9, verdict="n/a")
        s2 = vuln(kind="suggestion", category="capability", rule="create", symbol="", line=9, verdict="n/a")
        self.assertEqual(len(r.merge([], [g1, g2, s1, s2])), 4)

    def test_scanner_hit_near_a_verified_lens_finding_is_not_unverified(self):
        run = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(run, ignore_errors=True))
        root = run / "root"
        scanner = af.finalise(vuln(category="secrets", rule="generic-api-key", symbol="", file="src/appsettings.json",
                                   line=5, verdict="plausible", sources=["gitleaks:generic-api-key"], title="Secret in source"))
        lens = vuln(category="secrets", rule="generic-api-key", symbol="PaymentGateway:ApiKey", file="src/appsettings.json",
                    line=5, verdict="proven", sources=["lens:security"], title="Payment key committed")
        (run / "meta.json").write_text(json.dumps(META), encoding="utf-8")
        (run / "coverage.json").write_text(json.dumps(COVERAGE), encoding="utf-8")
        af.dump_findings([scanner], run / "scanner-findings.json")
        af.dump_findings([lens], run / "lens-findings.json")
        af.dump_findings([], run / "suppressed.json")
        with redirect_stdout(io.StringIO()) as out:
            r.main(["--run", str(run), "--root", str(root)])
        md = (root / out.getvalue().strip()).read_text(encoding="utf-8")
        self.assertNotIn("Unverified scanner hit", md)
        self.assertIn("gitleaks:generic-api-key", md)

    def test_merge_keeps_lineless_advisories_apart(self):
        x = vuln(category="dependency-cve", verdict="advisory", line=None, rule="GHSA-1", symbol="a", file="p.lock")
        y = vuln(category="dependency-cve", verdict="advisory", line=None, rule="GHSA-2", symbol="b", file="p.lock")
        self.assertEqual(len(r.merge([x, y], [])), 2)


class Baseline(unittest.TestCase):
    def test_baseline_new_open_fixed(self):
        A, B, C = (af.finalise(vuln(symbol=s, rule=s, line=n)) for s, n in (("A", 10), ("B", 50), ("C", 90)))
        current, fixed = r.apply_baseline([B, C], [A, B], None)
        status = {f.symbol: f.status for f in current}
        self.assertEqual(status, {"B": "open", "C": "new"})
        self.assertEqual([f.symbol for f in fixed], ["A"])

    def test_baseline_with_stale_ids_still_matches(self):
        old = af.finalise(vuln(symbol="A", rule="A"))
        old.id = "stale0000000"
        current, fixed = r.apply_baseline([af.finalise(vuln(symbol="A", rule="A"))], [old], None)
        self.assertEqual([f.status for f in current], ["open"])
        self.assertEqual(fixed, [])

    def test_vanished_suggestion_is_not_fixed(self):
        old = af.finalise(vuln(kind="suggestion", category="capability", rule="cancel-reason", verdict="n/a"))
        current, fixed = r.apply_baseline([], [old], None)
        self.assertEqual((current, fixed), ([], []))

    def test_scanner_only_finding_is_not_fixed_when_its_tool_did_not_run(self):
        dep = af.finalise(vuln(category="dependency-cve", verdict="advisory", rule="GHSA-1", symbol="pkg",
                               file="p.lock", line=None, sources=["osv-scanner:GHSA-1"]))
        cov = {"osv-scanner": {"status": "failed"}}
        current, fixed = r.apply_baseline([], [dep], None, coverage=cov)
        self.assertEqual(fixed, [])
        self.assertEqual([f.status for f in current], ["not re-checked"])
        current, fixed = r.apply_baseline([], [dep], None, coverage={"osv-scanner": {"status": "ran"}})
        self.assertEqual([f.status for f in fixed], ["fixed"])

    def test_finding_in_unchecked_file_is_not_fixed(self):
        A = af.finalise(vuln(symbol="A", rule="A", file="src/Late.cs"))
        current, fixed = r.apply_baseline([], [A], None, unchecked={"src/Late.cs"})
        self.assertEqual((fixed, [f.status for f in current]), ([], ["not re-checked"]))

    def test_partial_baseline_only_fixes_in_scope(self):
        A = af.finalise(vuln(symbol="A", rule="A", file="src/Out.cs"))
        current, fixed = r.apply_baseline([], [A], {"src/Orders.cs"})
        self.assertEqual(fixed, [])
        self.assertEqual([(f.symbol, f.status) for f in current], [("A", "not re-checked")])


class Render(unittest.TestCase):
    def render(self, findings, suppressed=(), fixed=(), meta=None):
        return r.render(meta or META, [af.finalise(f) for f in findings], [af.finalise(f) for f in suppressed],
                        COVERAGE, list(fixed))

    def test_render_sections_in_order(self):
        text = self.render([
            vuln(),
            vuln(kind="weakness", category="logic", rule="l", symbol="L", line=80, impact="medium"),
            vuln(kind="gap", category="requirement", rule="REQ-1", symbol="", line=None, file="src/Orders.cs",
                 requirement={"source": "docs/spec.md", "text": "Cancel writes an audit log", "status": "missing"}),
            vuln(kind="suggestion", category="capability", rule="rate-limit", symbol="", verdict="n/a",
                 title="No rate limiting on login"),
        ])
        order = [r.SECTION_VULNS, r.SECTION_GAPS, r.SECTION_SUGGESTIONS, r.SECTION_SUPPRESSED,
                 r.SECTION_CHANGES, r.SECTION_NOT_COVERED]
        positions = [text.index("## " + s) for s in order]
        self.assertEqual(positions, sorted(positions))
        self.assertLess(text.index("Verdict:"), positions[0])
        self.assertLess(text.index("Coverage:"), positions[0])
        gaps = text[positions[1]:positions[2]]
        self.assertIn("Cancel writes an audit log", gaps)
        self.assertIn("missing", gaps)

    def test_suggestions_never_in_vulnerabilities(self):
        text = self.render([vuln(kind="suggestion", category="capability", rule="rl", verdict="n/a",
                                 title="No rate limiting on login")])
        vulns = text[text.index("## " + r.SECTION_VULNS):text.index("## " + r.SECTION_GAPS)]
        self.assertNotIn("rate limiting", vulns)
        sugg = text[text.index("## " + r.SECTION_SUGGESTIONS):text.index("## " + r.SECTION_SUPPRESSED)]
        self.assertIn("rate limiting", sugg)

    def test_zero_findings_never_says_clean(self):
        text = self.render([])
        low = text.lower()
        for phrase in ("lgtm", "no issues", "all clear"):
            self.assertNotIn(phrase, low)
        self.assertIn("0 proven findings in the checked scope", text)
        self.assertIn("12 files", text)

    def test_not_covered_lists_missing_scanners_and_unverified(self):
        meta = dict(META, unverified=[{"title": "Possible IDOR in Get", "file": "src/A.cs", "reason": "run limit"}],
                    not_covered=["web/ (no React rules)"])
        text = self.render([], meta=meta)
        nc = text[text.index("## " + r.SECTION_NOT_COVERED):]
        self.assertIn("semgrep", nc)
        self.assertIn("Possible IDOR in Get", nc)
        self.assertIn("web/ (no React rules)", nc)

    def test_suppressed_counts_by_reason(self):
        text = self.render([], suppressed=[vuln(verdict="refuted", fix_hint="parameterised query", symbol="Q", rule="q"),
                                           vuln(verdict="refuted", fix_hint="parameterised query", symbol="R", rule="r")])
        sup = text[text.index("## " + r.SECTION_SUPPRESSED):text.index("## " + r.SECTION_CHANGES)]
        self.assertIn("parameterised query", sup)
        self.assertIn("2", sup)


class Cli(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.addCleanup(self._t.cleanup)
        self.root = Path(self._t.name) / "root"
        self.run_dir = Path(self._t.name) / "run"
        self.run_dir.mkdir()

    def write_run(self, lens, meta=None):
        (self.run_dir / "meta.json").write_text(json.dumps(meta or META), encoding="utf-8")
        (self.run_dir / "coverage.json").write_text(json.dumps(COVERAGE), encoding="utf-8")
        af.dump_findings([], self.run_dir / "scanner-findings.json")
        af.dump_findings(lens, self.run_dir / "lens-findings.json")
        af.dump_findings([], self.run_dir / "suppressed.json")

    def main(self, *extra):
        out = io.StringIO()
        with redirect_stdout(out):
            code = r.main(["--run", str(self.run_dir), "--root", str(self.root), *extra])
        return code, out.getvalue().strip()

    def test_refuted_or_low_confidence_lens_entries_are_suppressed(self):
        self.write_run([vuln(symbol="R", rule="r", verdict="refuted", title="Refuted thing"),
                        vuln(symbol="L", rule="l", verdict="plausible", confidence=3, title="Weak thing", line=300),
                        vuln(kind="suggestion", category="capability", rule="s", symbol="", verdict="n/a",
                             confidence=5, title="A suggestion")])
        _, out = self.main()
        md = (self.root / out).read_text(encoding="utf-8")
        vulns = md[md.index("## " + r.SECTION_VULNS):md.index("## " + r.SECTION_GAPS)]
        self.assertNotIn("Refuted thing", vulns)
        self.assertNotIn("Weak thing", vulns)
        self.assertIn("A suggestion", md[md.index("## " + r.SECTION_SUGGESTIONS):])
        sup = md[md.index("## " + r.SECTION_SUPPRESSED):md.index("## " + r.SECTION_CHANGES)]
        self.assertEqual(sup.count("`"), 4)  # two suppressed ids

    def test_second_run_same_day_keeps_first_and_uses_it_as_baseline(self):
        self.write_run([vuln(symbol="A", rule="A")], meta=dict(META, time="0900"))
        _, first = self.main()
        self.write_run([vuln(symbol="B", rule="B", line=200)], meta=dict(META, time="1405"))
        _, second = self.main()
        self.assertNotEqual(first, second)
        self.assertTrue((self.root / first).is_file())
        self.assertEqual(second, "outputs/demo/audit/2026-11-29-1405-full.md")
        md = (self.root / second).read_text(encoding="utf-8")
        self.assertIn("1 fixed", md)

    def test_distinct_scanner_hit_survives_a_refuted_neighbour_rule(self):
        run = self.run_dir
        hit10 = vuln(category="security", rule="sqli", symbol="L:aaaa", line=10, verdict="plausible", sources=["semgrep:sqli"], title="hit10")
        hit200 = vuln(category="security", rule="sqli", symbol="L:bbbb", line=200, verdict="plausible", sources=["semgrep:sqli"], title="hit200")
        (run / "meta.json").write_text(json.dumps(META), encoding="utf-8")
        (run / "coverage.json").write_text(json.dumps(COVERAGE), encoding="utf-8")
        af.dump_findings([af.finalise(hit10), af.finalise(hit200)], run / "scanner-findings.json")
        af.dump_findings([], run / "lens-findings.json")
        af.dump_findings([vuln(category="security", rule="sqli", symbol="Repo.Find", line=10, verdict="refuted",
                               fix_hint="parameterised")], run / "suppressed.json")
        _, out = self.main()
        md = (self.root / out).read_text(encoding="utf-8")
        self.assertIn("Unverified scanner hit: hit200", md)
        self.assertNotIn("hit10", md)

    def test_report_never_contains_canary(self):
        self.write_run([vuln(evidence="config has password=CANARY123"),
                        vuln(kind="gap", category="requirement", rule="REQ-2", symbol="", line=None,
                             requirement={"source": "spec.md", "text": "token=CANARY123 never logged", "status": "partial"})])
        code, out = self.main()
        self.assertEqual(code, 0)
        md = (self.root / out).read_text(encoding="utf-8")
        js = (self.root / out).with_suffix(".json").read_text(encoding="utf-8")
        self.assertNotIn("CANARY123", md)
        self.assertNotIn("CANARY123", js)
        self.assertEqual(out, "outputs/demo/audit/2026-11-29-full.md")

    def test_cli_writes_report_and_uses_latest_baseline(self):
        self.write_run([vuln(symbol="A", rule="A")])
        self.main()
        meta2 = dict(META, date="2026-11-30")
        self.write_run([vuln(symbol="B", rule="B", line=200)], meta=meta2)
        _, out = self.main()
        md = (self.root / out).read_text(encoding="utf-8")
        changes = md[md.index("## " + r.SECTION_CHANGES):md.index("## " + r.SECTION_NOT_COVERED)]
        self.assertIn("1 new", changes)
        self.assertIn("1 fixed", changes)


if __name__ == "__main__":
    unittest.main()
