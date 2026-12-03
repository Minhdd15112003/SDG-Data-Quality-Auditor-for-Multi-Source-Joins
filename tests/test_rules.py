"""Kiểm thử bộ quy tắc bằng unittest (không cần cài thêm gói)."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

import pandas as pd

from qa import evaluate, ingest, privacy, rules

ROOT = Path(__file__).resolve().parent.parent


def provinces():
    return pd.DataFrame([
        {"geo_code": "01", "geo_name": "Hà Nội", "aliases": "Ha Noi"},
        {"geo_code": "02", "geo_name": "Hà Giang", "aliases": "Ha Giang"},
        {"geo_code": "03", "geo_name": "Sơn La", "aliases": "Son La"},
    ])


def frame(rows):
    return pd.DataFrame(rows, columns=["geo", "period", "value", "unit"]).astype(str)


MAPPING = {"geo": "geo", "period": "period", "value": "value", "unit": "unit"}


def detect(a_rows, b_rows, cfg=None):
    return rules.detect(frame(a_rows), MAPPING, frame(b_rows), MAPPING,
                        provinces(), cfg)


class RuleTests(unittest.TestCase):
    def test_missing_period_inside_range(self):
        result = detect(
            [["01", 2018, 50, "%"], ["01", 2020, 52, "%"]],
            [["01", 2018, 50, "%"], ["01", 2019, 51, "%"], ["01", 2020, 52, "%"]],
        )
        keys = {(i.type, i.geo_code, i.period) for i in result.issues}
        self.assertIn(("missing_period", "01", 2019), keys)

    def test_unit_mismatch_table_and_per_geo(self):
        result = detect(
            [["01", 2018, 80, "%"], ["01", 2019, 90, "%"],
             ["02", 2018, 80, "%"], ["02", 2019, 90, "%"]],
            [["01", 2018, 0.80, "tỉ lệ"], ["01", 2019, 0.90, "tỉ lệ"],
             ["02", 2018, 80, "tỉ lệ"], ["02", 2019, 90, "tỉ lệ"]],
        )
        keys = {(i.type, i.geo_code, i.period) for i in result.issues}
        self.assertIn(("unit_mismatch", None, None), keys)
        self.assertIn(("unit_mismatch", "02", None), keys)
        self.assertNotIn(("unit_mismatch", "01", None), keys)

    def test_duplicate_and_key_mismatch(self):
        result = detect(
            [["01", 2018, 50, "%"], ["01", 2019, 52, "%"],
             ["01", 2019, 53, "%"], ["02", 2018, 60, "%"]],
            [["01", 2018, 50, "%"]],
        )
        keys = {(i.type, i.geo_code, i.period) for i in result.issues}
        self.assertIn(("duplicate_key", "01", 2019), keys)
        self.assertIn(("key_mismatch", "02", None), keys)

    def test_implausible_percent(self):
        result = detect(
            [["01", 2018, 150, "%"]],
            [["01", 2018, 50, "%"]],
        )
        keys = {(i.type, i.geo_code, i.period) for i in result.issues}
        self.assertIn(("implausible_value", "01", 2018), keys)

    def test_clean_pair_has_no_issue(self):
        result = detect(
            [["01", 2018, 50, "%"], ["01", 2019, 51, "%"]],
            [["01", 2018, 50, "%"], ["01", 2019, 51, "%"]],
        )
        self.assertEqual(result.issues, [])

    def test_fuzzy_name_still_joins(self):
        result = detect(
            [["01", 2018, 50, "%"]],
            [["Hanoi", 2018, 0.5, "tỉ lệ"]],
        )
        keys = {(i.type, i.geo_code, i.period) for i in result.issues}
        self.assertIn(("key_mismatch", "01", 2018), keys)


class PrivacyTests(unittest.TestCase):
    def test_personal_column_blocks(self):
        df = pd.DataFrame({"geo_code": ["01", "02"], "email": ["a@x.vn", "b@y.vn"]})
        findings = privacy.scan(df)
        self.assertTrue(privacy.is_blocked(findings))

    def test_aggregate_passes(self):
        df = pd.DataFrame({"geo_code": ["01", "02"], "period": ["2019", "2020"],
                           "value": ["50", "51"]})
        self.assertFalse(privacy.is_blocked(privacy.scan(df)))


class SampleDataTests(unittest.TestCase):
    def test_sample_precision_recall(self):
        a_bytes = (ROOT / "data/source_a.csv").read_bytes()
        b_bytes = (ROOT / "data/source_b.csv").read_bytes()
        labels = json.loads((ROOT / "data/labels.json").read_text(encoding="utf-8"))
        a, b = ingest.read_csv_bytes(a_bytes), ingest.read_csv_bytes(b_bytes)
        prov = pd.read_csv(ROOT / "data/provinces.csv", dtype=str, keep_default_na=False)
        result = rules.detect(a, ingest.guess_mapping(a), b,
                              ingest.guess_mapping(b), prov)
        score = evaluate.score(result.issues, labels)
        self.assertEqual((score["precision"], score["recall"]), (1.0, 1.0))
        self.assertEqual(len(labels), 16)
        self.assertEqual(len(result.issues), len(labels))


if __name__ == "__main__":
    unittest.main()
