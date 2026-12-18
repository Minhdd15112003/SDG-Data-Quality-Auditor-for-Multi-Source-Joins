"""Kiểm thử giao diện: tự ánh xạ khi nạp mẫu, không có checkbox đồng ý gửi AI, fallback rõ nguồn."""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

from src import audit
from src.load import load_sample_pair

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

    load_button = next(b for b in at.button if "Nạp cặp mẫu" in b.label)
    load_button.click().run()
    assert not at.exception

    at.sidebar.radio[0].set_value("2. Ánh xạ cột và đơn vị").run()
    assert not at.exception
    selects = {s.key: s for s in at.selectbox}
    assert selects["map_a_entity_code"].value == "geoAreaCode"
    assert selects["map_a_value"].value == "value"
    assert selects["map_b_entity_code"].value == "countryiso3code"
    assert "geoAreaCode" in selects["map_a_entity_code"].options
    assert "geoAreaCode" in selects["map_a_value"].options
    assert "entity_code_raw" not in selects["map_a_entity_code"].options
    assert all(s.label == "Chọn cột trong file CSV" for k, s in selects.items() if k.startswith("map_"))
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
