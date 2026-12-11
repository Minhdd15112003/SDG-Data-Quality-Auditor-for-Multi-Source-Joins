"""Kiểm thử catalog, benchmark, metrics và validator AI (không cần mạng)."""

from __future__ import annotations

import unittest

from qa import ai, benchmark, catalog, metrics, rules

GOOD_ROW = {"Nguồn": "A", "Dòng": 2, "Địa phương (gốc)": "01",
            "Kỳ": 2019, "Giá trị (gốc)": "50", "Đơn vị (gốc)": "%"}


def issue():
    return rules.Issue(
        id="x", type="unit_mismatch", severity="high", source="A",
        geo_code="01", geo_name="Hà Nội", period=2019, rule="R2",
        explanation="", suggestion="", rows=[GOOD_ROW],
    )


class CatalogTests(unittest.TestCase):
    def test_same_error_same_message(self):
        first = catalog.render("missing_period", source="A", period=2019,
                               geo_name="Hà Nội", counterpart="B")
        second = catalog.render("missing_period", source="A", period=2019,
                                geo_name="Hà Nội", counterpart="B")
        self.assertEqual(first.explanation, second.explanation)
        self.assertEqual(first.message_key, second.message_key)

    def test_different_error_different_key(self):
        first = catalog.render("missing_period", source="A", period=2019,
                               geo_name="Hà Nội", counterpart="B")
        second = catalog.render("missing_period", source="A", period=2020,
                                geo_name="Hà Nội", counterpart="B")
        self.assertNotEqual(first.message_key, second.message_key)

    def test_missing_slot_raises(self):
        with self.assertRaises(ValueError):
            catalog.render("missing_period", source="A")

    def test_type_has_catalog_entry(self):
        for type_ in catalog.TYPES:
            self.assertIn(type_, catalog.DEFAULT_BY_TYPE)


class BenchmarkTests(unittest.TestCase):
    def test_generated_cases_are_valid(self):
        cases = benchmark.make_cases(10, 2026)
        self.assertEqual(len(cases), 10)
        for spec in cases:
            ok, reason = benchmark._validate(spec)
            self.assertTrue(ok, reason)

    def test_clean_case_has_no_issue(self):
        cases = benchmark.load_cases("dev")
        clean = [c for c in cases if c["family"] == "clean"]
        self.assertTrue(clean)
        for spec in clean[:5]:
            self.assertEqual(benchmark.detect_case(spec).issues, [])

    def test_each_family_detected(self):
        cases = benchmark.load_cases("dev")
        seen = set()
        for spec in cases:
            if spec["family"] in seen:
                continue
            seen.add(spec["family"])
            kinds = {i.type for i in benchmark.detect_case(spec).issues}
            self.assertEqual(kinds, set(spec["expected"]), spec["family"])
        self.assertEqual(seen, set(benchmark.FAMILIES))

    def test_rule_messages_consistent(self):
        cases = benchmark.load_cases("dev")
        result = metrics.consistency(benchmark.rule_predictions(cases))
        self.assertTrue(result["consistent"], result)
        self.assertGreater(result["issues"], 0)


class MetricsTests(unittest.TestCase):
    def test_perfect_predictions(self):
        cases = [{"case_id": "c1", "family": "missing_period",
                  "expected": ["missing_period"], "anchor_geo": "01",
                  "anchor_period": 2019}]
        preds = {"c1": [{"type": "missing_period", "geo_code": "01",
                         "period": 2019}]}
        score = metrics.score(cases, preds)
        self.assertEqual((score["precision"], score["recall"],
                          score["f1"]), (1.0, 1.0, 1.0))
        self.assertEqual(score["exact_match"], 1.0)
        self.assertEqual(score["localization_rate"], 1.0)

    def test_extra_detection_counts_as_false_positive(self):
        cases = [{"case_id": "c1", "family": "clean", "expected": []}]
        preds = {"c1": [{"type": "implausible_value", "geo_code": "01",
                         "period": 2019}]}
        score = metrics.score(cases, preds)
        self.assertEqual(score["fp"], 1)
        self.assertEqual(score["clean_false_positive_rate"], 1.0)

    def test_consistency_flags_two_messages(self):
        preds = {"c1": [
            {"type": "missing_period", "geo_code": "01", "period": 2019,
             "message_key": "a", "explanation": "A"},
            {"type": "missing_period", "geo_code": "01", "period": 2019,
             "message_key": "b", "explanation": "B"},
        ]}
        self.assertFalse(metrics.consistency(preds)["consistent"])


class AIValidatorTests(unittest.TestCase):
    def test_forbidden_numeric_proposal_is_rejected(self):
        data = {"proposals": [{
            "type": "trend_deviation", "source": "A", "geo_code": "01",
            "period": 2019, "evidence_rows": [{"source": "A", "row": 2}],
            "slots": {},
        }]}
        result = ai._validate(data, [issue()], [], {}, ai.AIConfig(model="m"))
        self.assertEqual(result.proposals, [])
        self.assertTrue(any("không được phép" in e for e in result.errors))

    def test_proposal_with_bad_evidence_is_rejected(self):
        data = {"proposals": [{
            "type": "key_mismatch", "source": "A", "geo_code": "01",
            "period": 2019, "evidence_rows": [{"source": "A", "row": 999}],
            "slots": {},
        }]}
        result = ai._validate(data, [issue()], [], {}, ai.AIConfig(model="m"))
        self.assertEqual(result.proposals, [])

    def test_offline_without_api_key(self):
        result = ai.review([issue()], config=ai.AIConfig(model="m"))
        self.assertEqual(result.status, "offline")


if __name__ == "__main__":
    unittest.main()
