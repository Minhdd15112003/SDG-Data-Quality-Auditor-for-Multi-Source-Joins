"""AI quyết định phát hiện trên dữ liệu thô; mọi lỗi đều fallback nguyên lần sang quy tắc."""

from __future__ import annotations

import json
import threading
from pathlib import Path

import pandas as pd
import pytest

from src import ai, ai_detect, evaluate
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


def test_call_streams_and_parses_json(monkeypatch) -> None:
    from types import SimpleNamespace
    import openai

    seen: dict = {}

    class FakeCompletions:
        def create(self, **kwargs):
            seen.update(kwargs)

            def chunks():
                for part in ('{"ok": ', "true}"):
                    yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=part))])
                yield SimpleNamespace(choices=[])

            return chunks()

    class FakeClient:
        def __init__(self, **kwargs):
            self.chat = SimpleNamespace(completions=FakeCompletions())

    monkeypatch.setenv("AI_KEY", "k")
    monkeypatch.setenv("AI_API", "http://127.0.0.1:9")
    monkeypatch.setenv("MODEL_ID", "m")
    monkeypatch.setattr(openai, "OpenAI", FakeClient)
    assert ai._call("payload", "system", "name", {"type": "object"}, timeout=5) == {"ok": True}
    assert seen["stream"] is True
    assert seen["model"] == "m"


def test_call_retries_transient_and_fails_fast_otherwise(monkeypatch) -> None:
    import openai
    import httpx
    from openai import APIStatusError
    from types import SimpleNamespace

    monkeypatch.setenv("AI_KEY", "k")
    monkeypatch.setenv("AI_API", "http://127.0.0.1:9")
    monkeypatch.setenv("MODEL_ID", "m")
    monkeypatch.setattr(ai.time, "sleep", lambda *_: None)

    def status_error(code: int):
        request = httpx.Request("POST", "http://127.0.0.1:9/v1")
        response = httpx.Response(code, request=request)
        return APIStatusError("err", response=response, body=None)

    class FlakyCompletions:
        def __init__(self, failures):
            self.failures = list(failures)
            self.calls = 0

        def create(self, **kwargs):
            self.calls += 1
            if self.failures:
                raise self.failures.pop(0)

            def chunks():
                yield SimpleNamespace(
                    choices=[SimpleNamespace(delta=SimpleNamespace(content='{"ok": true}'))])

            return chunks()

    def install(failures):
        completions = FlakyCompletions(failures)
        client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
        monkeypatch.setattr(openai, "OpenAI", lambda **kwargs: client)
        return completions

    remote = install([httpx.RemoteProtocolError("peer closed connection")])
    assert ai._call("p", "s", "n", {}, timeout=5) == {"ok": True}
    assert remote.calls == 2

    rate = install([status_error(429), status_error(503)])
    assert ai._call("p", "s", "n", {}, timeout=5) == {"ok": True}
    assert rate.calls == 3

    bad_request = install([status_error(400), status_error(400)])
    with pytest.raises(APIStatusError):
        ai._call("p", "s", "n", {}, timeout=5)
    assert bad_request.calls == 1

    always = install([httpx.RemoteProtocolError("peer closed") for _ in range(3)])
    with pytest.raises(httpx.RemoteProtocolError):
        ai._call("p", "s", "n", {}, timeout=5)
    assert always.calls == 3


def test_call_retries_truncated_stream_but_not_finished_bad_json(monkeypatch) -> None:
    import openai
    from types import SimpleNamespace

    monkeypatch.setenv("AI_KEY", "k")
    monkeypatch.setenv("AI_API", "http://127.0.0.1:9")
    monkeypatch.setenv("MODEL_ID", "m")
    monkeypatch.setattr(ai.time, "sleep", lambda *_: None)

    def chunk(content=None, finish=None):
        return SimpleNamespace(choices=[SimpleNamespace(
            delta=SimpleNamespace(content=content), finish_reason=finish)])

    class Completions:
        def __init__(self, streams):
            self.streams = list(streams)
            self.calls = 0

        def create(self, **kwargs):
            self.calls += 1
            return iter(self.streams.pop(0))

    def install(streams):
        completions = Completions(streams)
        client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
        monkeypatch.setattr(openai, "OpenAI", lambda **kwargs: client)
        return completions

    cut = install([[chunk('{"ok": ')], [chunk('{"ok": true}', "stop")]])
    assert ai._call("p", "s", "n", {}, timeout=5) == {"ok": True}
    assert cut.calls == 2

    malformed = install([[chunk("not json", "stop")], [chunk('{"ok": true}', "stop")]])
    with pytest.raises(json.JSONDecodeError):
        ai._call("p", "s", "n", {}, timeout=5)
    assert malformed.calls == 1


def test_stale_cache_delete_under_lock_keeps_fresh_ai_entry(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(ai, "CACHE_PATH", tmp_path / "cache.json")
    stale = {"mapping": {}, "code_scheme": "auto", "source": "fallback", "notes": "", "meta": {}}
    fresh = {"mapping": {"value": "value"}, "code_scheme": "iso3", "source": "ai", "notes": "", "meta": {}}
    ai._write_cache("k", stale)
    entered, release = threading.Event(), threading.Event()
    real_delete = ai._delete_cache_keys

    def slow_delete(keys):
        entered.set()
        release.wait(timeout=5)
        real_delete(keys)

    monkeypatch.setattr(ai, "_delete_cache_keys", slow_delete)
    found: list = []
    reader = threading.Thread(target=lambda: found.append(ai._cached_ai("k")))
    reader.start()
    written = threading.Event()
    writer: threading.Thread | None = None
    try:
        assert entered.wait(timeout=5)
        writer = threading.Thread(target=lambda: (ai._write_cache("k", fresh), written.set()))
        writer.start()
        assert not written.wait(timeout=0.2)
    finally:
        release.set()
    reader.join(timeout=5)
    if writer is not None:
        writer.join(timeout=5)
    assert found == [None]
    assert ai._read_cache()["k"] == fresh


def test_ai_fallback_not_cached_and_stale_fallback_dropped(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(ai, "CACHE_PATH", tmp_path / "cache.json")
    monkeypatch.setenv("AI_KEY", "k")
    monkeypatch.setenv("AI_API", "http://127.0.0.1:9")
    monkeypatch.setenv("MODEL_ID", "m")
    headers = ["entity_code", "year", "value"]

    def boom(*args, **kwargs):
        raise RuntimeError("InternalServerError")

    monkeypatch.setattr(ai, "_call", boom)
    assert ai.suggest_mapping(headers)["source"] == "fallback"
    assert ai.explain_alert({"rule_id": "VALUE_DIFF", "evidence": {}})["source"] == "fallback"
    assert ai._read_cache() == {}

    def good_mapping(*args, **kwargs):
        return {
            "mapping": {"entity_code": "entity_code", "year": "year", "value": "value"},
            "code_scheme": "iso3", "notes": "",
        }

    monkeypatch.setattr(ai, "_call", good_mapping)
    assert ai.suggest_mapping(headers)["source"] == "ai"
    key = next(iter(ai._read_cache()))
    ai._write_cache(key, {"mapping": {}, "code_scheme": "auto", "source": "fallback", "notes": "", "meta": {}})
    assert ai.suggest_mapping(headers)["source"] == "ai"

    def good_explain(*args, **kwargs):
        return {"explanation": "Giải thích", "next_step": "Kiểm tra"}

    monkeypatch.setattr(ai, "_call", good_explain)
    alert = {"rule_id": "VALUE_DIFF", "evidence": {}}
    assert ai.explain_alert(alert)["source"] == "ai"
    explain_key = next(k for k in ai._read_cache() if k != key)
    ai._write_cache(explain_key, {"explanation": "x", "next_step": "y", "source": "fallback", "meta": {}})
    assert ai.explain_alert(alert)["source"] == "ai"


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


def test_invalid_live_ai_response_is_not_cached(monkeypatch, tmp_path) -> None:
    _enable_ai(monkeypatch, tmp_path)
    raw_a, a = _frames([{"value_raw": "10"}], "A")
    raw_b, b = _frames([{"value_raw": "20"}], "B")
    calls = 0

    def bad_call(*args, **kwargs):
        nonlocal calls
        calls += 1
        return {"alerts": [_alert(rule_id="RULE_KHONG_CO")]}

    monkeypatch.setattr(ai, "_call", bad_call)
    bad = detect_with_ai(a, b, RULES, raw_a=raw_a, raw_b=raw_b)
    assert bad["detector_source"] == "rule_fallback"
    assert calls == 1
    assert not ai.CACHE_PATH.exists() or not json.loads(
        ai.CACHE_PATH.read_text(encoding="utf-8"))

    def good_call(*args, **kwargs):
        nonlocal calls
        calls += 1
        return {"alerts": []}

    monkeypatch.setattr(ai, "_call", good_call)
    good = detect_with_ai(a, b, RULES, raw_a=raw_a, raw_b=raw_b)
    assert good["detector_source"] == "ai"
    assert calls == 2
    cached = json.loads(ai.CACHE_PATH.read_text(encoding="utf-8"))
    assert len(cached) == 1 and next(iter(cached)).startswith("detect:")


def test_invalid_cached_ai_decision_is_dropped_not_sticky(monkeypatch, tmp_path) -> None:
    _enable_ai(monkeypatch, tmp_path)
    raw_a, a = _frames([{"value_raw": "10"}], "A")
    raw_b, b = _frames([{"value_raw": "20"}], "B")
    monkeypatch.setattr(ai, "_call", lambda *args, **kwargs: {"alerts": []})
    first = detect_with_ai(a, b, RULES, raw_a=raw_a, raw_b=raw_b)
    assert first["detector_source"] == "ai"
    cache = json.loads(ai.CACHE_PATH.read_text(encoding="utf-8"))
    key = next(iter(cache))
    assert key.startswith("detect:")
    cache[key]["alerts"] = [_alert(rule_id="RULE_KHONG_CO")]
    ai.CACHE_PATH.write_text(json.dumps(cache), encoding="utf-8")

    monkeypatch.setattr(ai, "_call", lambda *args, **kwargs: (_ for _ in ()).throw(
        AssertionError("cache lỗi thì không gọi AI")))
    second = detect_with_ai(a, b, RULES, raw_a=raw_a, raw_b=raw_b)
    assert second["detector_source"] == "rule_fallback"
    assert key not in json.loads(ai.CACHE_PATH.read_text(encoding="utf-8"))

    monkeypatch.setattr(ai, "_call", lambda *args, **kwargs: {"alerts": []})
    third = detect_with_ai(a, b, RULES, raw_a=raw_a, raw_b=raw_b)
    assert third["detector_source"] == "ai"
    assert third["ai_meta"]["live"] == 1


def test_no_key_does_not_reuse_detection_cache(monkeypatch, tmp_path) -> None:
    _enable_ai(monkeypatch, tmp_path)
    raw_a, a = _frames([{"value_raw": "10"}], "A")
    raw_b, b = _frames([{"value_raw": "20"}], "B")
    monkeypatch.setattr(ai, "_call", lambda *args, **kwargs: {"alerts": []})
    cached = detect_with_ai(a, b, RULES, raw_a=raw_a, raw_b=raw_b)
    assert cached["detector_source"] == "ai"
    assert ai.CACHE_PATH.exists()
    monkeypatch.delenv("AI_KEY", raising=False)
    monkeypatch.setattr(ai, "_call", lambda *args, **kwargs: (_ for _ in ()).throw(
        AssertionError("không có key thì không được gọi AI")))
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
    monkeypatch.delenv("AI_KEY", raising=False)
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


def test_chunks_cap_near_20_rows_and_keep_entity_together() -> None:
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
    monkeypatch.setattr(ai_detect, "CHUNK_MAX_WORKERS", 1)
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


def test_parallel_chunks_keep_deterministic_order(monkeypatch, tmp_path) -> None:
    _enable_ai(monkeypatch, tmp_path)
    counts = {iso: 2 for iso in ("ARG", "BLR", "IND", "NGA", "TLS", "UKR")}
    raw_a, a = _multi_frames(counts, "A")
    raw_b, b = _multi_frames(counts, "B")

    def make_call(barrier: threading.Barrier | None = None):
        def call(payload_text, *args, **kwargs):
            if barrier is not None:
                barrier.wait(timeout=2)
            rows = json.loads(payload_text)["rows"]["A"]
            return {"alerts": [{
                "rule_id": "VALUE_DIFF", "severity": "REVIEW", "side": "A",
                "rows": [{"side": "A", "source_row": rows[0][0]}],
                "reason": "lệch giá trị",
            }]}
        return call

    monkeypatch.setattr(ai_detect, "CHUNK_MAX_WORKERS", 1)
    monkeypatch.setattr(ai, "CACHE_PATH", tmp_path / "seq.json")
    monkeypatch.setattr(ai, "_call", make_call())
    seq = detect_with_ai(a, b, RULES, raw_a=raw_a, raw_b=raw_b)
    assert seq["detector_source"] == "ai" and seq["ai_meta"]["live"] == 2
    signature = lambda res: [
        (x["rule_id"], x["iso3"], x["year"], x["source_row"]) for x in res["alerts"]
    ]

    monkeypatch.setattr(ai_detect, "CHUNK_MAX_WORKERS", 4)
    monkeypatch.setattr(ai, "CACHE_PATH", tmp_path / "par.json")
    monkeypatch.setattr(ai, "_call", make_call(threading.Barrier(2)))
    par = detect_with_ai(a, b, RULES, raw_a=raw_a, raw_b=raw_b)
    assert par["detector_source"] == "ai" and par["ai_meta"]["live"] == 2
    assert signature(par) == signature(seq)


def test_run_seed_reproduces_metrics_from_recorded_ai_decisions(monkeypatch, tmp_path) -> None:
    """run_seed cùng seed, cùng store, AI lỗi sau lần ghi vẫn cho điểm như nhau."""
    _enable_ai(monkeypatch, tmp_path)
    # Cặp nhỏ 2 năm × 3 địa phương đủ để kiểm tra tái lập mà không chạy 233 lô dữ liệu đầy đủ.
    raw_a, a = _multi_frames({"ARG": 2, "BLR": 2, "IND": 2}, "A")
    raw_b, b = _multi_frames({"ARG": 2, "BLR": 2, "IND": 2}, "B")
    rules = load_rules()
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