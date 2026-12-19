"""Kiểm thử giao diện: tự ánh xạ khi nạp mẫu, không có checkbox đồng ý gửi AI, fallback rõ nguồn."""

from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from src import ai, ai_detect, audit
from src.load import load_sample_pair
from src.ui import ROLE_LABELS

APP = str(Path(__file__).resolve().parents[1] / "app.py")


def test_sample_pair_can_keep_csv_headers() -> None:
    raw = load_sample_pair("pair1", mapped=False)
    assert "geoAreaCode" in raw["a"].columns
    assert "countryiso3code" in raw["b"].columns
    assert "entity_code_raw" not in raw["a"].columns
    assert "entity_code_raw" in load_sample_pair("pair1")["a"].columns


def test_sample_load_auto_maps_without_ai_consent(monkeypatch) -> None:
    # Chặn .env nạp key thật để test chạy offline, dùng bộ quy tắc dự phòng.
    monkeypatch.setenv("AI_KEY", "")
    monkeypatch.setattr(audit, "log_event", lambda *args, **kwargs: None)

    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    assert not at.exception

    load_button = next(b for b in at.button if "Nạp cặp cùng đơn vị" in b.label)
    load_button.click().run()
    assert not at.exception

    at.sidebar.radio[0].set_value("2. Ánh xạ & đơn vị").run()
    assert not at.exception
    selects = {s.key: s for s in at.selectbox}
    assert selects["map_a_entity_code"].value == "geoAreaCode"
    assert selects["map_a_value"].value == "value"
    assert selects["map_b_entity_code"].value == "countryiso3code"
    assert "geoAreaCode" in selects["map_a_entity_code"].options
    assert "geoAreaCode" in selects["map_a_value"].options
    assert "entity_code_raw" not in selects["map_a_entity_code"].options
    for role, label in ROLE_LABELS.items():
        assert selects[f"map_a_{role}"].label == label
        assert selects[f"map_b_{role}"].label == label
    assert selects["scheme_a"].value == "m49"
    assert selects["scheme_b"].value == "iso3"

    # Chỉ có checkbox xác nhận ánh xạ, không có checkbox đồng ý gửi dữ liệu cho AI.
    checkbox_labels = [c.label.lower() for c in at.checkbox]
    assert len(checkbox_labels) == 1
    assert "xác nhận ánh xạ" in checkbox_labels[0]
    info_text = " ".join(str(x.value) for x in at.info)
    assert "AI" in info_text

    at.checkbox[0].check().run()
    run_button = next(b for b in at.button if "Chạy kiểm tra chất lượng" in b.label)
    run_button.click().run()
    assert not at.exception
    # Không có key: vẫn hiện thanh tiến trình hoàn tất bằng bộ quy tắc dự phòng.
    assert at.progress[0].value == 100
    assert "94 dòng" in at.progress[0].text
    assert "không gọi AI" in at.progress[0].text

    at.sidebar.radio[0].set_value("3. Kết quả").run()
    assert not at.exception
    warning_text = " ".join(str(w.value) for w in at.warning)
    assert "quy tắc dự phòng" in warning_text


@pytest.mark.parametrize("fail_first", [False, True])
def test_api_error_progress_and_fallback(monkeypatch, tmp_path, fail_first) -> None:
    monkeypatch.setenv("AI_KEY", "test-key")
    monkeypatch.setenv("AI_API", "http://127.0.0.1:9")
    monkeypatch.setenv("MODEL_ID", "test-model")
    monkeypatch.setattr(ai, "CACHE_PATH", tmp_path / "cache.json")
    monkeypatch.setattr(ai_detect, "CHUNK_MAX_WORKERS", 1)
    monkeypatch.setattr(audit, "log_event", lambda *args, **kwargs: None)
    calls = 0

    def flaky(*args, **kwargs):
        nonlocal calls
        calls += 1
        if fail_first or calls > 1:
            raise RuntimeError("429")
        return {"alerts": []}

    monkeypatch.setattr(ai, "_call", flaky)
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    assert not at.exception
    next(b for b in at.button if "Nạp cặp cùng đơn vị" in b.label).click().run()
    at.sidebar.radio[0].set_value("2. Ánh xạ & đơn vị").run()
    at.checkbox[0].check().run()
    next(b for b in at.button if "Chạy kiểm tra chất lượng" in b.label).click().run()
    assert not at.exception
    assert calls == (1 if fail_first else 2)
    progress_text = at.progress[0].text
    if fail_first:
        assert "AI lỗi trước lô đầu tiên (0/4 lô)" in progress_text
    else:
        assert "Đã xử lý 1/4 lô · 33/94 dòng" in progress_text
    assert "→ chuyển quy tắc dự phòng." in progress_text
    warning_text = " ".join(str(w.value) for w in at.warning)
    assert "quy tắc dự phòng" in warning_text
    assert "Lỗi AI (RuntimeError)" in warning_text


def _all_text(at) -> str:
    parts = []
    for name in ("markdown", "caption", "info", "warning", "success", "error", "header", "subheader"):
        for item in getattr(at, name, []) or []:
            parts.append(str(getattr(item, "value", item)))
    return " ".join(parts)


def test_pair2_unit_mismatch_demo_flow(monkeypatch) -> None:
    monkeypatch.setenv("AI_KEY", "")
    monkeypatch.setattr(audit, "log_event", lambda *args, **kwargs: None)

    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    assert not at.exception

    next(b for b in at.button if "Nạp demo khác đơn vị" in b.label).click().run()
    assert not at.exception
    next(b for b in at.button if "Tiếp: Kiểm tra ánh xạ" in b.label).click().run()
    assert not at.exception

    text = _all_text(at)
    assert "Đơn vị hai nguồn khác nhau: A = PER_100_POP, B = COUNT" in text
    inputs = {t.key: t for t in at.text_input}
    assert inputs["unit_a"].value == "PER_100_POP"
    assert inputs["unit_b"].value == "COUNT"

    at.checkbox[0].check().run()
    next(b for b in at.button if "Chạy kiểm tra chất lượng" in b.label).click().run()
    assert not at.exception
    next(b for b in at.button if "Xem kết quả" in b.label).click().run()
    assert not at.exception

    text = _all_text(at)
    assert "Chưa thể so sánh giá trị 17.6.1" in text
    assert "PER_100_POP" in text and "COUNT" in text
    button_labels = [b.label for b in at.button]
    assert any("Đơn vị & giá trị (1)" in label for label in button_labels)
    assert "Đơn vị khai báo khác nhau" in text
    assert "PER_100_POP" in text

    next(b for b in at.button if "Duyệt cảnh báo này" in b.label).click().run()
    assert not at.exception
    assert "4. Duyệt cảnh báo" in _all_text(at)

    save = next(b for b in at.button if "Ghi quyết định" in b.label)
    save.click().run()
    assert not at.exception
    assert any("Bắt buộc nhập tên người duyệt." in str(e.value) for e in at.error)

    reviewer = next(t for t in at.text_input if t.label == "Tên người duyệt *")
    reviewer.set_value("Nguyen Van A")
    decision = next(r for r in at.radio if r.label == "Quyết định")
    decision.set_value("Bỏ qua").run()
    assert not at.exception
    next(b for b in at.button if "Ghi quyết định" in b.label).click().run()
    assert not at.exception
    assert any("Bỏ qua bắt buộc ghi lý do." in str(e.value) for e in at.error)

    decision = next(r for r in at.radio if r.label == "Quyết định")
    decision.set_value("Xác nhận lỗi").run()
    assert not at.exception
    next(b for b in at.button if "Ghi quyết định" in b.label).click().run()
    assert not at.exception
    assert any("Đã ghi quyết định" in str(s.value) for s in at.success)
    assert "Đã duyệt 1/" in at.progress[0].text
