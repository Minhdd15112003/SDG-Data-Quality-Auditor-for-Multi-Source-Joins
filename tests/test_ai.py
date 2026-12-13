"""AI chỉ gợi ý/giải thích; thiếu key hoặc lỗi không được đổi kết quả phát hiện."""

from __future__ import annotations

import pandas as pd

from src import ai
from src.load import scan_upload
from src.privacy import PrivacyError
from src.rules import detect_all, load_rules

RULES = load_rules()


def _pair() -> tuple[pd.DataFrame, pd.DataFrame]:
    from src.normalize import normalize_frame

    rows = [{
        "source_id": "A", "source_file": "A.csv", "source_row": 2,
        "entity_code_raw": "AFG", "entity_name_raw": "Afghanistan",
        "year_raw": "2020", "indicator_raw": "X", "dimensions_raw": "",
        "value_raw": "10", "unit_raw": "PERCENT",
    }]
    a = normalize_frame(pd.DataFrame(rows), code_scheme="auto", indicator_default="X")
    b = a.copy()
    b["source_id"] = "B"
    b["source_file"] = "B.csv"
    return a, b


def test_no_key_falls_back(monkeypatch) -> None:
    monkeypatch.delenv("SUBQ_API_KEY", raising=False)
    monkeypatch.delenv("AI_KEY", raising=False)
    assert not ai.available()
    result = ai.suggest_mapping(["entity_code", "year", "value"])
    assert result["source"] == "fallback"
    assert result["mapping"]["value"] == "value"


def test_api_error_falls_back(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(ai, "CACHE_PATH", tmp_path / "cache.json")
    monkeypatch.setenv("SUBQ_API_KEY", "not-a-real-key")
    monkeypatch.setenv("SUBQ_BASE_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("SUBQ_MODEL", "test")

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
    a, b = _pair()
    before = detect_all(a, b, RULES)
    monkeypatch.setenv("SUBQ_API_KEY", "x")
    monkeypatch.setattr(ai, "_call", lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("429")))
    ai.suggest_mapping(["entity_code", "year", "value"])
    ai.explain_alert(before["alerts"][0] if before["alerts"] else {"rule_id": "X", "evidence": {}})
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
