"""Kiểm thử tiêm lỗi, tái lập và ánh xạ cột bị đổi tên."""

from __future__ import annotations

import pandas as pd

from src.evaluate import clean_pair
from src.inject import inject_pair
from src.load import frame_from_mapping, suggest_mapping
from src.normalize import normalize_frame
from src.rules import detect_all, load_rules

RULES = load_rules()


def _run(a: pd.DataFrame, b: pd.DataFrame, schema_issues=None) -> dict:
    return detect_all(a, b, RULES,
                      mapping_confirmed=False, schema_issues=schema_issues)


def test_same_seed_reproduces_ground_truth_and_alerts() -> None:
    a, b, _ = clean_pair()
    first = inject_pair(a, b, 101, errors_per_type=3, year_start=2015, year_end=2025)
    second = inject_pair(a, b, 101, errors_per_type=3, year_start=2015, year_end=2025)
    pd.testing.assert_frame_equal(first["ground_truth"], second["ground_truth"])
    assert first["a"].equals(second["a"])
    left = _run(first["a"], first["b"])["alerts"]
    right = _run(second["a"], second["b"])["alerts"]
    assert [x["alert_id"] for x in left] == [x["alert_id"] for x in right]
    assert [x["evidence"] for x in left] == [x["evidence"] for x in right]


def test_renamed_value_column_maps_without_crash() -> None:
    df = pd.DataFrame({
        "entity_code_raw": ["AFG"], "entity_name_raw": ["Afghanistan"],
        "year": ["2020"], "gia_tri": ["10"], "unit": ["PERCENT"], "indicator": ["X"],
    })
    mapping = suggest_mapping(list(df.columns))
    assert mapping["value"] == "gia_tri"
    raw = frame_from_mapping(df, filename="A.csv", source_id="A", mapping=mapping,
                             indicator_default="X")
    a = normalize_frame(raw, code_scheme="auto", indicator_default="X")
    b = a.copy()
    b["source_id"] = "B"
    result = _run(a, b, schema_issues=[{
        "side": "A", "source_file": "A.csv", "role": "value",
        "suggested_column": "gia_tri", "confirmed": False,
    }])
    assert any(x["rule_id"] == "SCHEMA_COLUMN" for x in result["alerts"])


def test_duplicate_injection_does_not_multiply_join() -> None:
    a, b, _ = clean_pair()
    injected = inject_pair(a, b, 1, errors_per_type=2, year_start=2015, year_end=2025)
    result = _run(injected["a"], injected["b"])
    assert any(x["rule_id"] == "KEY_DUPLICATE" for x in result["alerts"])
    assert result["stats"]["duplicates_removed_a"] > 0
    assert len(result["merged"]) == result["stats"]["outer_rows"]


def test_arbitrary_csv_headers_load_with_schema_alert_without_blocking() -> None:
    from src.load import frame_from_mapping, scan_upload, schema_issues_for

    data = b"cot_a,cot_b\nfoo,bar\nbaz,qux\n"
    df, meta = scan_upload(data, "la.csv")
    assert meta["rows"] == 2
    mapping = suggest_mapping(list(df.columns))
    raw_a = frame_from_mapping(
        df, filename="la.csv", source_id="A", mapping=mapping,
        code_scheme="auto", indicator_default="X", unit_default="PERCENT",
    )
    raw_b = frame_from_mapping(
        df, filename="lb.csv", source_id="B", mapping=mapping,
        code_scheme="auto", indicator_default="X", unit_default="PERCENT",
    )
    a = normalize_frame(raw_a, code_scheme="auto", indicator_default="X", unit_default="PERCENT")
    b = normalize_frame(raw_b, code_scheme="auto", indicator_default="X", unit_default="PERCENT")
    issues = (schema_issues_for("A", "la.csv", mapping)
              + schema_issues_for("B", "lb.csv", mapping))
    result = detect_all(a, b, RULES, mapping_confirmed=True, schema_issues=issues)
    schema_alerts = [x for x in result["alerts"] if x["rule_id"] == "SCHEMA_COLUMN"]
    assert len(schema_alerts) == 6
    assert all(x["iso3"] is None and x["year"] is None for x in schema_alerts)
