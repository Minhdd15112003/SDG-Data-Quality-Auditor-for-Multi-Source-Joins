"""Kiểm thử quy tắc: mỗi quy tắc có ca dương tính và âm tính."""

from __future__ import annotations

import pandas as pd
import pytest

from src.keys import normalize_code
from src.normalize import normalize_frame
from src.rules import detect_all, load_rules

RULES = load_rules()
BASE = {
    "entity_name_raw": "Afghanistan",
    "year_raw": "2020",
    "indicator_raw": "X",
    "dimensions_raw": "",
    "value_raw": "10",
    "unit_raw": "PERCENT",
}


def frame(rows: list[dict], source_id: str = "A", scheme: str = "auto") -> pd.DataFrame:
    raw_rows = []
    for number, extra in enumerate(rows, start=2):
        row = {**BASE, "source_id": source_id, "source_file": f"{source_id}.csv",
               "source_row": number, "entity_code_raw": "AFG", **extra}
        raw_rows.append(row)
    raw = pd.DataFrame(raw_rows)
    return normalize_frame(raw, code_scheme=scheme, indicator_default="X")


def ids(result: dict) -> list[str]:
    return [alert["rule_id"] for alert in result["alerts"]]


def test_m49_codes_are_padded() -> None:
    assert normalize_code("4", "m49").iso3 == "AFG"
    assert normalize_code("004", "m49").iso3 == "AFG"
    assert normalize_code("4", "m49").format_note
    assert normalize_code("999", "m49").iso3 is None


def test_schema_column_positive_and_negative() -> None:
    a, b = frame([{}]), frame([{}], "B")
    issue = [{"side": "A", "source_file": "A.csv", "role": "value", "confirmed": False}]
    assert "SCHEMA_COLUMN" in ids(detect_all(a, b, RULES, schema_issues=issue))
    assert "SCHEMA_COLUMN" not in ids(detect_all(a, b, RULES))


def test_key_unmapped_positive_and_negative() -> None:
    bad_a = frame([{"entity_code_raw": "999"}], "A", "m49")
    bad_b = frame([{"entity_code_raw": "ZZZ"}], "B", "iso3")
    assert "KEY_UNMAPPED" in ids(detect_all(bad_a, bad_b, RULES))
    a, b = frame([{}]), frame([{}], "B")
    assert "KEY_UNMAPPED" not in ids(detect_all(a, b, RULES))


def test_key_name_mismatch_positive_and_negative() -> None:
    bad = frame([{"entity_code_raw": "AFG", "entity_name_raw": "Albania"}])
    good = frame([{}])
    b = frame([{}], "B")
    assert "KEY_NAME_MISMATCH" in ids(detect_all(bad, b, RULES))
    assert "KEY_NAME_MISMATCH" not in ids(detect_all(good, b, RULES))


def test_key_format_positive_and_negative() -> None:
    bad = frame([{"entity_code_raw": "4"}], "A", "m49")
    good = frame([{"entity_code_raw": "004"}], "A", "m49")
    b = frame([{}], "B")
    assert "KEY_FORMAT" in ids(detect_all(bad, b, RULES))
    assert "KEY_FORMAT" not in ids(detect_all(good, b, RULES))


def test_duplicates_do_not_multiply_join_rows() -> None:
    a = frame([{}, {"value_raw": "10"}])
    b = frame([{}], "B")
    result = detect_all(a, b, RULES)
    assert "KEY_DUPLICATE" in ids(result)
    assert len(result["merged"]) == 1
    assert result["stats"]["duplicates_removed_a"] == 1
    assert "KEY_DUPLICATE" not in ids(detect_all(frame([{}]), b, RULES))


def test_period_missing_one_positive_and_negative() -> None:
    both = [{"year_raw": "2019"}, {"year_raw": "2020"}]
    a = frame([{"year_raw": "2020"}])
    b = frame(both, "B")
    assert "PERIOD_MISSING_ONE" in ids(detect_all(a, b, RULES))
    assert "PERIOD_MISSING_ONE" not in ids(detect_all(frame(both), b, RULES))


def test_period_gap_both_positive_and_negative() -> None:
    years = [{"year_raw": "2019"}, {"year_raw": "2021"}]
    a, b = frame(years), frame(years, "B")
    result = detect_all(a, b, RULES)
    gaps = [x for x in result["alerts"] if x["rule_id"] == "PERIOD_GAP_BOTH"]
    assert [x["year"] for x in gaps] == [2020]
    full = [{"year_raw": "2019"}, {"year_raw": "2020"}, {"year_raw": "2021"}]
    assert "PERIOD_GAP_BOTH" not in ids(detect_all(frame(full), frame(full, "B"), RULES))


def test_unit_declared_mismatch_positive_and_negative() -> None:
    a = frame([{}])
    b = frame([{"unit_raw": "COUNT"}], "B")
    result = detect_all(a, b, RULES)
    assert "UNIT_DECLARED_MISMATCH" in ids(result)
    assert result["stats"]["comparison_blocked"]
    assert "UNIT_DECLARED_MISMATCH" not in ids(detect_all(a, frame([{}], "B"), RULES))


def test_unit_scale_suspect_positive_and_negative() -> None:
    a = frame([{"value_raw": "10"}])
    b = frame([{"value_raw": "1000"}], "B")
    assert "UNIT_SCALE_SUSPECT" in ids(detect_all(a, b, RULES))
    same = frame([{"value_raw": "10"}], "B")
    assert "UNIT_SCALE_SUSPECT" not in ids(detect_all(a, same, RULES))


def test_value_diff_positive_and_negative() -> None:
    a = frame([{"value_raw": "10"}])
    b = frame([{"value_raw": "20"}], "B")
    assert "VALUE_DIFF" in ids(detect_all(a, b, RULES))
    close = frame([{"value_raw": "10.5"}], "B")
    assert "VALUE_DIFF" not in ids(detect_all(a, close, RULES))


def test_alerts_have_required_fields() -> None:
    a = frame([{"entity_code_raw": "999"}], "A", "m49")
    b = frame([{"value_raw": "20"}], "B")
    for alert in detect_all(a, b, RULES)["alerts"]:
        assert set(alert) >= {
            "alert_id", "rule_id", "severity", "iso3", "year",
            "source_file", "source_row", "raw_rows", "evidence", "rule_version",
        }


def test_detector_does_not_import_injection_or_ground_truth() -> None:
    from pathlib import Path

    for name in ("rules.py", "merge.py", "normalize.py", "keys.py"):
        text = (Path("src") / name).read_text(encoding="utf-8")
        assert "inject" not in text
        assert "ground_truth" not in text


@pytest.mark.parametrize("missing", [[], [None]])
def test_empty_mapping_does_not_crash(missing: list) -> None:
    a, b = frame([{}]), frame([{}], "B")
    if missing:
        a = a.iloc[0:0]
        b = b.iloc[0:0]
    assert detect_all(a, b, RULES)["alerts"] is not None
