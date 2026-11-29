"""Tests for mcp-spike/audit_findings.py — findings schema, fingerprint, severity, masking. Stdlib only."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mcp-spike"))

import audit_findings as af  # noqa: E402


def f(**kw):
    base = dict(kind="vulnerability", category="authz", title="Missing auth", file="src/A.cs", line=10,
                symbol="OrdersController.Cancel", impact="high", verdict="proven", rule="missing-authorize")
    base.update(kw)
    return af.Finding(**base)


class Severity(unittest.TestCase):
    def test_severity_table(self):
        cases = [
            (dict(verdict="proven", impact="high", reachable_unauthenticated=True), "Critical"),
            (dict(verdict="proven", impact="high", reachable_unauthenticated=False), "High"),
            (dict(verdict="proven", impact="high", reachable_unauthenticated=None), "High"),
            (dict(verdict="proven", impact="medium"), "Medium"),
            (dict(verdict="proven", impact="low"), "Low"),
            (dict(verdict="plausible", impact="high", reachable_unauthenticated=True), "High"),
            (dict(verdict="plausible", impact="high", reachable_unauthenticated=False), "Medium"),
            (dict(verdict="plausible", impact="medium"), "Low"),
            (dict(verdict="plausible", impact="low"), "Info"),
        ]
        for kw, want in cases:
            self.assertEqual(af.compute_severity(f(**kw)), want, kw)

    def test_suggestion_is_always_info(self):
        self.assertEqual(af.compute_severity(f(kind="suggestion", verdict="proven", impact="high",
                                               reachable_unauthenticated=True)), "Info")

    def test_advisory_severity(self):
        self.assertEqual(af.compute_severity(f(verdict="advisory", impact="high")), "High")
        self.assertEqual(af.compute_severity(f(verdict="advisory", impact="medium")), "Medium")
        self.assertEqual(af.compute_severity(f(verdict="advisory", impact="low")), "Low")
        self.assertEqual(af.compute_severity(f(verdict="advisory", impact="high", reachable_unauthenticated=True)),
                         "Critical")

    def test_refuted_has_no_severity(self):
        self.assertEqual(af.compute_severity(f(verdict="refuted")), "")


class Fingerprint(unittest.TestCase):
    def test_fingerprint_ignores_title_and_line(self):
        a, b = f(title="Missing auth", line=10), f(title="No [Authorize] on Cancel", line=42)
        self.assertEqual(af.fingerprint(a), af.fingerprint(b))
        self.assertNotEqual(af.fingerprint(a), af.fingerprint(f(symbol="OrdersController.Create")))
        self.assertEqual(len(af.fingerprint(a)), 12)

    def test_fingerprint_ignores_category(self):
        self.assertEqual(af.fingerprint(f(category="startup/dependency-injection")), af.fingerprint(f(category="logic")))

    def test_unknown_kind_becomes_weakness(self):
        x = af.finalise(f(kind="rule-violation", verdict="proven", impact="medium"))
        self.assertEqual(x.kind, "weakness")
        self.assertEqual(x.severity, "Medium")

    def test_fingerprint_normalises_path(self):
        self.assertEqual(af.fingerprint(f(file="./src/A.cs")), af.fingerprint(f(file="src\\A.cs")))

    def test_fingerprint_stable_without_line(self):
        dep = f(kind="vulnerability", category="dependency-cve", rule="GHSA-xxxx", file="packages.lock.json",
                line=None, symbol="Newtonsoft.Json", verdict="advisory")
        self.assertEqual(af.fingerprint(dep), af.fingerprint(af.from_dict(af.to_dict(dep))))


class Masking(unittest.TestCase):
    def test_masked_hides_secrets(self):
        m = af.masked(f(evidence="found password=hunter2 in config", title="token=abcSECRET1 exposed",
                        fix_hint="rotate api_key=zzzSECRET9",
                        kind="gap", requirement={"source": "spec.md", "text": "secret: hunter2 must not log"}))
        for text in (m.evidence, m.title, m.fix_hint, m.requirement["text"]):
            self.assertNotIn("hunter2", text)
            self.assertNotIn("SECRET1", text)
            self.assertNotIn("SECRET9", text)
        self.assertIn("•••", m.evidence)

    def test_finalise_sets_id_and_severity(self):
        x = af.finalise(f(evidence="password=hunter2"))
        self.assertEqual(x.id, af.fingerprint(x))
        self.assertEqual(x.severity, "High")
        self.assertNotIn("hunter2", x.evidence)


class GarbageIn(unittest.TestCase):
    """Model and scanner output the code must not trust as written."""

    def test_json_shaped_and_prose_secrets_are_masked(self):
        value = "Zx9" + "q4Lm" * 8 + "T"  # 36 chars, alnum, like a real gateway key
        m = af.masked(f(evidence='appsettings has "ApiKey": "' + value + '" under PaymentGateway',
                        title="PaymentGateway:ApiKey is " + value,
                        fix_hint="'ClientSecret' : '" + value + "'",
                        sources=["gitleaks:api_key=" + value], symbol="PaymentGateway:ApiKey"))
        for text in (m.evidence, m.title, m.fix_hint, " ".join(m.sources)):
            self.assertNotIn(value, text)
        self.assertEqual(m.symbol, "PaymentGateway:ApiKey")

    def test_prose_about_a_key_is_not_masked(self):
        self.assertEqual(af.masked(f(title="Payment gateway API key is committed")).title,
                         "Payment gateway API key is committed")

    def test_kind_impact_verdict_are_case_insensitive(self):
        self.assertEqual(af.finalise(f(kind="Suggestion", impact="High", reachable_unauthenticated=True)).severity, "Info")
        self.assertEqual(af.finalise(f(kind="Suggestion")).kind, "suggestion")
        self.assertEqual(af.finalise(f(kind="Vulnerability", impact="High", verdict="Proven",
                                       reachable_unauthenticated=True)).severity, "Critical")
        self.assertEqual(af.finalise(f(impact="critical", reachable_unauthenticated=False)).severity, "High")

    def test_unknown_impact_rounds_up_to_medium(self):
        self.assertEqual(af.finalise(f(impact="severe")).severity, "Medium")

    def test_gaps_and_suggestions_without_rule_stay_distinct(self):
        g1 = f(kind="gap", rule="", symbol="", requirement={"source": "s.md", "text": "Cancel writes an audit log"})
        g2 = f(kind="gap", rule="", symbol="", requirement={"source": "s.md", "text": "Only staff can cancel"})
        self.assertNotEqual(af.fingerprint(g1), af.fingerprint(g2))
        s1, s2 = f(kind="suggestion", rule="", symbol="", title="No list endpoint"), f(kind="suggestion", rule="", symbol="", title="No create endpoint")
        self.assertNotEqual(af.fingerprint(s1), af.fingerprint(s2))
        self.assertEqual(af.fingerprint(f(kind="gap", rule="REQ-1", requirement={"source": "a", "text": "x"})),
                         af.fingerprint(f(kind="gap", rule="REQ-1", requirement={"source": "a", "text": "reworded"})))


class RoundTrip(unittest.TestCase):
    def test_round_trip_and_unknown_keys(self):
        x = f(sources=["lens:security"], requirement=None)
        d = af.to_dict(x)
        self.assertEqual(af.from_dict(d), x)
        d["unexpected"] = 1
        self.assertEqual(af.from_dict(d), x)

    def test_load_and_dump(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "x.json"
            self.assertEqual(af.load_findings(p), [])
            af.dump_findings([f()], p)
            self.assertEqual(af.load_findings(p), [f()])


if __name__ == "__main__":
    unittest.main()
