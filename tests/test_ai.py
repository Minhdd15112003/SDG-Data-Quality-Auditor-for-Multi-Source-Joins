"""AI quyết định phát hiện trên dữ liệu thô; mọi lỗi đều fallback nguyên lần sang quy tắc."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from src import ai, evaluate
from src.ai_detect import _build_chunks, detect_with_ai
from src.evaluate import clean_pair, run_seed
from src.load import scan_upload
from src.privacy import PrivacyError
from src.rules import detect_all, load_rules

RULES = load_rules()


def _frames(rows: list[dict], side: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    from src.normalize import normalize_frame

    data = []
    for i, row in enumerate(rows):
        row = dict(row)
        row.setdefault("source_id", side)
        row.setdefault("source_file", f"{side}.csv")
        row.setdefault("source_row", i + 2)
        row.setdefault("entity_code_raw", "AFG")
        row.setdefault("entity_name_raw", "Afghanistan")
        row.setdefault("year_raw", "2020")
        row.setdefault("indicator_raw", "X")
        row.setdefault("dimensions_raw", "")
        row.setdefault("unit_raw", "PERCENT")
        data.append(row)
    raw = pd.DataFrame(data)
    return raw, normalize_frame(raw, code_scheme="auto", indicator_default="X")


def _enable_ai(monkeypatch, tmp_path: Path) -> None:
    """AI bật giả lập, cache riêng theo tmp_path, không đọc .env thật."""
    monkeypatch.setattr(ai, "CACHE_PATH", tmp_path / "cache.json")
    monkeypatch.setenv("AI_KEY", "test-key")
    monkeypatch.setenv("AI_API", "http://127.0.0.1:9")
    monkeypatch.setenv("MODEL_ID", "test-model")


def _alert(rule_id="VALUE_DIFF", severity="REVIEW", side="A", rows=None, reason="lệch giá trị"):
    if rows is None:
        rows = [{"side": side, "source_row": 2}] if side in ("A", "B") else []
    return {
        "rule_id": rule_id, "severity": severity, "side": side,
        "rows": rows, "reason": reason,
    }


def _run(raw_a, a, raw_b, b, monkeypatch, tmp_path, alerts, cache_name="cache.json"):
    monkeypatch.setattr(ai, "CACHE_PATH", tmp_path / cache_name)
    monkeypatch.setattr(ai, "_call", lambda *args, **kwargs: {"alerts": alerts})
    return detect_with_ai(a, b, RULES, raw_a=raw_a, raw_b=raw_b)


# --- ai.py: gợi ý ánh xạ / giải thích chỉ phụ thuộc AI, không đổi kết quả phát hiện ---

def test_no_key_falls_back(monkeypatch) -> None:
    monkeypatch.delenv("SUBQ_API_KEY", raising=False)
    monkeypatch.delenv("AI_KEY", raising=False)
    assert not ai.available()
    result = ai.suggest_mapping(["entity_code", "year", "value"])
    assert result["source"] == "fallback"
    assert result["mapping"]["value"] == "value"


def test_api_error_falls_back(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(ai, "CACHE_PATH", tmp_path / "cache.json")
    monkeypatch.setenv("AI_KEY", "not-a-real-key")
    monkeypatch.setenv("AI_API", "http://127.0.0.1:9")
    monkeypatch.setenv("MODEL_ID", "test")

    def boom(*args, **kwargs):
        raise TimeoutError("timeout")

    monkeypatch.setattr(ai, "_call", boom)
    mapping = ai.suggest_mapping(["entity_code", "nam", "gia_tri"])
    assert mapping["source"] == "fallback"
    assert mapping["mapping"]["value"] == "gia_tri"
    explanation = ai.explain_alert({"rule_id": "VALUE_DIFF", "severity": "REVIEW", "evidence": {}})
    assert explanation["source"] == "fallback"
    assert "VALUE_DIFF" in explanation["explanation"]


def test_ai_does_not_change_detection(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(ai, "CACHE_PATH", tmp_path / "cache.json")
    raw_a, a = _frames([{"value_raw": "10"}], "A")
    raw_b, b = _frames([{"value_raw": "10"}], "B")
    before = detect_all(a, b, RULES)
    monkeypatch.setenv("AI_KEY", "x")
    monkeypatch.setattr(ai, "_call", lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("429")))
    ai.suggest_mapping(["entity_code", "year", "value"])
    ai.explain_alert({"rule_id": "X", "evidence": {}})
    after = detect_all(a, b, RULES)
    assert [x["alert_id"] for x in before["alerts"]] == [x["alert_id"] for x in after["alerts"]]


def test_email_file_rejected_before_any_ai_call(monkeypatch) -> None:
    def forbidden(*args, **kwargs):
        raise AssertionError("không được gọi AI khi file có dữ liệu cá nhân")

    monkeypatch.setattr(ai, "_call", forbidden)
    data = b"email,value\nan@example.com,1\n"
    try:
        scan_upload(data, "pii.csv")
    except PrivacyError as exc:
        assert exc.findings[0]["kind"]
    else:
        raise AssertionError("file email phải bị từ chối")


# --- detect_with_ai: quyết định AI hợp lệ ---

def test_ai_detection_is_used_when_alerts_valid(monkeypatch, tmp_path) -> None:
    _enable_ai(monkeypatch, tmp_path)
    raw_a, a = _frames([{"value_raw": "10"}], "A")
    raw_b, b = _frames([{"value_raw": "20"}], "B")
    result = _run(raw_a, a, raw_b, b, monkeypatch, tmp_path,
                  [_alert(severity="BLOCK", reason="giá trị lệch quá xa")])

    assert result["detector_source"] == "ai"
    assert len(result["alerts"]) == 1
    alert = result["alerts"][0]
    assert alert["decision_source"] == "ai"
    assert alert["severity"] == "BLOCK"
    assert alert["iso3"] == "AFG"
    assert alert["year"] == 2020
    assert alert["source_file"] == "A.csv"
    assert alert["source_row"] == 2
    # Trường kỹ thuật do hệ thống dựng, AI không trả về cũng không thiếu.
    assert alert["evidence"]["rows"][0]["source_row"] == 2
    assert result["ai_meta"]["live"] == 1


def test_ai_severity_controls_comparison_block(monkeypatch, tmp_path) -> None:
    """AI tự chọn mức độ; chỉ BLOCK của rule mức bảng mới chặn so sánh giá trị."""
    _enable_ai(monkeypatch, tmp_path)
    raw_a, a = _frames([{"value_raw": "10"}], "A")
    raw_b, b = _frames([{"value_raw": "20"}], "B")

    for severity, expect_block in (("REVIEW", False), ("BLOCK", True)):
        result = _run(raw_a, a, raw_b, b, monkeypatch, tmp_path,
                      [_alert(rule_id="UNIT_DECLARED_MISMATCH", severity=severity,
                              side="A", rows=[], reason="đơn vị khai báo khác nhau")],
                      cache_name=f"cache_{severity}.json")
        assert result["detector_source"] == "ai"
        assert result["stats"]["comparison_blocked"] is expect_block


def test_ai_table_alert_without_rows_resolves_side(monkeypatch, tmp_path) -> None:
    """SCHEMA_COLUMN rows rỗng: side chỉ bảng, hệ thống khớp với schema_issues."""
    _enable_ai(monkeypatch, tmp_path)
    raw_a, a = _frames([{"value_raw": "10"}], "A")
    raw_b, b = _frames([{"value_raw": "20"}], "B")
    issues = [{"side": "B", "source_file": "B.csv", "role": "value",
               "suggested_column": "gia_tri", "confirmed": False}]
    monkeypatch.setattr(ai, "_call", lambda *args, **kwargs: {"alerts": [
        _alert(rule_id="SCHEMA_COLUMN", severity="REVIEW", side="B", rows=[],
               reason="thiếu cột giá trị ở bảng B"),
    ]})
    result = detect_with_ai(a, b, RULES, raw_a=raw_a, raw_b=raw_b,
                            schema_issues=issues)
    assert result["detector_source"] == "ai"
    alert = result["alerts"][0]
    assert alert["source_file"] == "B.csv"
    assert alert["evidence"]["role"] == "value"


# --- detect_with_ai: cảnh báo không hợp lệ → fallback toàn bộ, không trộn ---

@pytest.mark.parametrize("kind", [
    "unknown_rule", "bad_ref", "empty_rows", "bad_severity", "bad_side", "bad_file",
])
def test_ai_invalid_alert_triggers_full_fallback_without_mixing(monkeypatch, tmp_path, kind) -> None:
    _enable_ai(monkeypatch, tmp_path)
    raw_a, a = _frames([{"value_raw": "10"}], "A")
    raw_b, b = _frames([{"value_raw": "20"}], "B")
    expected = detect_all(a, b, RULES)

    good = _alert()
    if kind == "unknown_rule":
        bad = _alert(rule_id="RULE_KHONG_CO")
    elif kind == "bad_ref":
        bad = _alert(rows=[{"side": "A", "source_row": 999}])
    elif kind == "empty_rows":
        bad = _alert(rule_id="VALUE_DIFF", rows=[])  # rule mức dòng bắt buộc có rows
    elif kind == "bad_severity":
        bad = _alert(severity="CRITICAL")
    elif kind == "bad_side":
        bad = _alert(side="C")
    else:  # bad_file: SCHEMA_COLUMN nhưng side không khớp schema_issues nào
        bad = _alert(rule_id="SCHEMA_COLUMN", side="A", rows=[])
        monkeypatch.setattr(ai, "_call", lambda *args, **kwargs: {"alerts": [bad]})
        result = detect_with_ai(a, b, RULES, raw_a=raw_a, raw_b=raw_b, schema_issues=[])
        assert result["detector_source"] == "rule_fallback"
        assert "không hợp lệ" in result["ai_meta"]["reason"]
        assert [x["rule_id"] for x in result["alerts"]] == [x["rule_id"] for x in expected["alerts"]]
        assert all(x["decision_source"] == "rule_fallback" for x in result["alerts"])
        return

    result = _run(raw_a, a, raw_b, b, monkeypatch, tmp_path, [bad])
    assert result["detector_source"] == "rule_fallback"
    assert "không hợp lệ" in result["ai_meta"]["reason"]
    assert [x["rule_id"] for x in result["alerts"]] == [x["rule_id"] for x in expected["alerts"]]
    assert all(x["decision_source"] == "rule_fallback" for x in result["alerts"])


@pytest.mark.parametrize("error", [
    TimeoutError("timeout"), RuntimeError("429"), ValueError("truncated JSON"),
    json.JSONDecodeError("cut", "", 0),
])
def test_ai_api_errors_fall_back_same_as_rules(monkeypatch, tmp_path, error) -> None:
    _enable_ai(monkeypatch, tmp_path)
    raw_a, a = _frames([{"value_raw": "10"}], "A")
    raw_b, b = _frames([{"value_raw": "20"}], "B")
    expected = detect_all(a, b, RULES)

    def boom(*args, **kwargs):
        raise error

    monkeypatch.setattr(ai, "_call", boom)
    result = detect_with_ai(
        a, b, RULES, raw_a=raw_a, raw_b=raw_b,
    )
    assert result["detector_source"] == "rule_fallback"
    assert result["ai_meta"]["reason"].startswith("Lỗi AI")
    assert [x["rule_id"] for x in result["alerts"]] == [x["rule_id"] for x in expected["alerts"]]
    assert all(x["decision_source"] == "rule_fallback" for x in result["alerts"])


def test_no_key_falls_back_for_detection(monkeypatch, tmp_path) -> None:
    _enable_ai(monkeypatch, tmp_path)
    monkeypatch.delenv("AI_KEY", raising=False)
    raw_a, a = _frames([{"value_raw": "10"}], "A")
    raw_b, b = _frames([{"value_raw": "20"}], "B")
    result = detect_with_ai(a, b, RULES, raw_a=raw_a, raw_b=raw_b)
    assert result["detector_source"] == "rule_fallback"
    assert result["ai_meta"]["reason"] == "Không có API key"


# --- Quyết định đã lưu tái lập cảnh báo và chỉ số theo seed ---

def test_ai_recorded_decisions_reproduce_alerts_and_metrics(monkeypatch, tmp_path) -> None:
    """Lần chạy ghi quyết định AI; chạy lại dùng bản ghi cho cùng cảnh báo/chỉ số, không gọi AI."""
    _enable_ai(monkeypatch, tmp_path)
    raw_a, a = _frames([{"value_raw": "10"}], "A")
    raw_b, b = _frames([{"value_raw": "20"}], "B")
    store = tmp_path / "store.json"

    def boom(*args, **kwargs):
        raise AssertionError("chạy lại không được gọi AI")

    alerts = [_alert(severity="BLOCK", reason="lệch giá trị")]
    monkeypatch.setattr(ai, "_call", lambda *args, **kwargs: {"alerts": alerts})
    first = detect_with_ai(a, b, RULES, raw_a=raw_a, raw_b=raw_b, store_path=store)
    monkeypatch.setattr(ai, "_call", boom)
    second = detect_with_ai(a, b, RULES, raw_a=raw_a, raw_b=raw_b, store_path=store)

    assert first["detector_source"] == second["detector_source"] == "ai"
    assert [x["rule_id"] for x in first["alerts"]] == [x["rule_id"] for x in second["alerts"]]
    assert [x["severity"] for x in first["alerts"]] == [x["severity"] for x in second["alerts"]]
    assert first["stats"] == second["stats"]
    assert second["ai_meta"]["recorded"] == 1
    assert json.loads(store.read_text(encoding="utf-8"))["complete"] is True


def _multi_frames(counts: dict[str, int], side: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    rows = []
    for iso3, count in counts.items():
        for year in range(2015, 2015 + count):
            rows.append({"entity_code_raw": iso3, "year_raw": str(year), "value_raw": "10"})
    return _frames(rows, side)


def test_chunks_cap_near_20_rows_and_keep_entity_together(monkeypatch, tmp_path) -> None:
    _enable_ai(monkeypatch, tmp_path)
    counts = {iso: 2 for iso in ("ARG", "BLR", "IND", "NGA", "TLS", "UKR")}
    raw_a, a = _multi_frames(counts, "A")
    raw_b, b = _multi_frames(counts, "B")
    chunks = _build_chunks(a, b, raw_a, raw_b)
    row_counts = [len(c["A"]) + len(c["B"]) for c in chunks]
    assert row_counts == [20, 4]
    assert all(len(c["A"]) == len(c["B"]) and len(c["A"]) % 2 == 0 for c in chunks)
    assert sorted(iso for c in chunks for iso in c["iso3s"]) == sorted(counts)
    # Một địa phương nhiều hơn 20 dòng vẫn nằm trọn trong lô riêng của nó.
    raw_big_a, big_a = _multi_frames({"AFG": 12, "AGO": 2}, "A")
    raw_big_b, big_b = _multi_frames({"AFG": 12, "AGO": 2}, "B")
    big_chunks = _build_chunks(big_a, big_b, raw_big_a, raw_big_b)
    assert [len(c["A"]) + len(c["B"]) for c in big_chunks] == [24, 4]
    assert big_chunks[0]["iso3s"] == ["AFG"]


def test_progress_callback_reports_chunks_and_rows_including_cache(monkeypatch, tmp_path) -> None:
    _enable_ai(monkeypatch, tmp_path)
    counts = {iso: 2 for iso in ("ARG", "BLR", "IND", "NGA", "TLS", "UKR")}
    raw_a, a = _multi_frames(counts, "A")
    raw_b, b = _multi_frames(counts, "B")
    monkeypatch.setattr(ai, "_call", lambda *args, **kwargs: {"alerts": []})
    calls: list[tuple[int, int, int, int]] = []
    result = detect_with_ai(
        a, b, RULES, raw_a=raw_a, raw_b=raw_b,
        on_progress=lambda *args: calls.append(args),
    )
    assert result["detector_source"] == "ai"
    assert calls == [(0, 2, 0, 24), (1, 2, 20, 24), (2, 2, 24, 24)]

    cached_calls: list[tuple[int, int, int, int]] = []

    def boom(*args, **kwargs):
        raise AssertionError("lần hai phải dùng cache, không gọi AI")

    monkeypatch.setattr(ai, "_call", boom)
    cached = detect_with_ai(
        a, b, RULES, raw_a=raw_a, raw_b=raw_b,
        on_progress=lambda *args: cached_calls.append(args),
    )
    assert cached["detector_source"] == "ai"
    assert cached["ai_meta"]["cache"] == 2
    assert cached_calls == calls


def test_run_seed_reproduces_metrics_from_recorded_ai_decisions(monkeypatch, tmp_path) -> None:
    """run_seed cùng seed, cùng store, AI lỗi sau lần ghi vẫn cho điểm như nhau."""
    _enable_ai(monkeypatch, tmp_path)
    rules = load_rules()
    a, b, _ = clean_pair()
    third_map, _scores = evaluate.completeness_thirds(a, b)
    baseline = detect_all(a, b, rules)["alerts"]
    store = tmp_path / "seed.json"

    def fake_call(*args, **kwargs):
        return {"alerts": []}

    monkeypatch.setattr(ai, "_call", fake_call)
    score1, run1 = run_seed(101, a, b, rules, baseline, third_map, tmp_path / "out",
                            2015, 2025, store_path=store, use_ai=True)
    assert run1["detector_source"] == "ai"

    def boom(*args, **kwargs):
        raise AssertionError("chạy lại không được gọi AI")

    monkeypatch.setattr(ai, "_call", boom)
    score2, run2 = run_seed(101, a, b, rules, baseline, third_map, tmp_path / "out",
                            2015, 2025, store_path=store, use_ai=True)
    assert run2["detector_source"] == "ai"
    assert run2["ai_meta"]["recorded"] > 0
    assert score1 == score2