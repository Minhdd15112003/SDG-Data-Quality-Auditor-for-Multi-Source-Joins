"""Ứng dụng Streamlit cho kiểm tra chất lượng dữ liệu SDG 17."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from html import escape
from pathlib import Path

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

from src import ai, audit, privacy, ui  # noqa: E402
from src.ai_detect import detect_with_ai  # noqa: E402
from src.evaluate import run_all  # noqa: E402
from src.load import (  # noqa: E402
    CORE_ROLES, MAX_FILE_MB, ROLES, SAMPLES_MANIFEST_PATH, LoadError, MappingError,
    frame_from_mapping, load_sample_pair, scan_upload, schema_issues_for,
    suggest_code_scheme, suggest_mapping as synonym_suggest,
)
from src.normalize import UNIT_UNKNOWN, normalize_frame  # noqa: E402
from src.rules import explain_alert_rule, load_rules  # noqa: E402

RULES = load_rules()
SEVERITIES = ["BLOCK", "REVIEW", "INFO"]
DECISIONS = ["Xác nhận lỗi", "Bỏ qua", "Cần kiểm tra thêm"]
SCHEME_OPTIONS = ["auto", "m49", "iso3", "iso2"]
SOURCE_LABELS = {
    "ai": "AI", "cache": "bộ đệm", "recorded": "quyết định đã lưu",
    "fallback": "dự phòng", "sample": "mẫu", "rule_fallback": "quy tắc dự phòng",
}
SOURCE_NAMES = {"un_sdg": "UN SDG", "world_bank": "World Bank"}

st.set_page_config(page_title="SDG 17 – Kiểm tra chất lượng dữ liệu", layout="wide")
ui.inject_theme()

for key, default in {
    "data": None, "mapping": {}, "result": None, "normalized": None, "raw": None,
    "reviews": [], "selected_alert_id": None, "focus_alert_id": None,
    "result_group": "all", "result_version": 0, "review_filter": "pending",
    "review_flash": None, "reviewer_name": "",
    "nav_page": "1. Nạp dữ liệu", "nav_extra": None,
}.items():
    st.session_state.setdefault(key, default)


def _source_label(source: object) -> str:
    return SOURCE_LABELS.get(str(source or ""), str(source or "—"))


def _sha(text: str) -> str:
    return text[:12] + "…" if text else "—"


def _log(event: str, payload: dict) -> None:
    try:
        audit.log_event(event, payload)
    except Exception:  # nhật ký không được làm hỏng giao diện
        pass


def _rule_label(rule_id: str) -> str:
    return RULES.get("labels_vi", {}).get(rule_id, rule_id)


def _labeled_reasons(text: object) -> str:
    if not text:
        return ""
    return "; ".join(_rule_label(part.strip()) for part in str(text).split(";") if part.strip())


def _go_to(page: str) -> None:
    st.session_state["_goto_page"] = page
    st.rerun()


def _reset_result_view() -> None:
    st.session_state.selected_alert_id = None
    st.session_state.focus_alert_id = None
    st.session_state.result_group = "all"
    st.session_state.result_version = int(st.session_state.get("result_version") or 0) + 1
    st.session_state.review_filter = "pending"
    st.session_state.reviews = []
    st.session_state.pop("review_flash", None)
    for key in ("flt_rules", "flt_sev", "flt_iso", "flt_year"):
        st.session_state.pop(key, None)


def _scope(alert: dict) -> str:
    iso3, year = alert.get("iso3"), alert.get("year")
    if iso3 and year:
        return f"{iso3} · {year}"
    if iso3:
        return str(iso3)
    if year:
        return f"Năm {year}"
    evidence = alert.get("evidence") or {}
    if alert.get("rule_id") == "SCHEMA_COLUMN":
        return "Mức bảng/cột"
    indicator = evidence.get("indicator") or ", ".join(
        str(x) for x in (evidence.get("indicators") or []) if x
    )
    if indicator:
        return f"Chỉ tiêu {indicator}"
    return "Toàn bộ chỉ tiêu"


def _sorted_alerts(alerts: list[dict]) -> list[dict]:
    return sorted(
        alerts,
        key=lambda a: (ui.severity_rank(a.get("severity")), a.get("alert_id") or ""),
    )


def _selected_rows(event: object) -> list[int]:
    selection = getattr(event, "selection", None)
    if selection is None and isinstance(event, dict):
        selection = event.get("selection")
    if selection is None:
        return []
    rows = getattr(selection, "rows", None)
    if rows is None and isinstance(selection, dict):
        rows = selection.get("rows")
    return list(rows or [])


def _raw_rows_by_side(alert: dict, raw_frames: dict) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {"a": [], "b": []}
    for ref in alert.get("raw_rows") or []:
        side = "a" if str(ref.get("source_id") or "").upper() == "A" else "b"
        source = raw_frames.get(side)
        if source is None or "source_row" not in getattr(source, "columns", []):
            continue
        hit = source[source["source_row"] == ref.get("source_row")]
        if not hit.empty:
            out[side].append(hit.iloc[0].to_dict())
    return out


def _source_name(meta: dict) -> str:
    return SOURCE_NAMES.get(str(meta.get("source") or ""), "Tệp tải lên")


def _load_config() -> dict:
    import yaml

    return yaml.safe_load((ROOT / "config" / "sources.yaml").read_text(encoding="utf-8"))


def _pair_label(pair_id: str) -> str:
    return _load_config()["pairs"][pair_id]["label_vi"]


def _pair_units(pair_id: str) -> tuple[str, str]:
    cfg = _load_config()
    pair = cfg["pairs"][pair_id]
    sources = cfg.get("sources") or {}

    def unit(spec: dict) -> str:
        if spec.get("source") == "un_sdg":
            series = (sources.get("un_sdg") or {}).get("series") or {}
            return str((series.get(spec.get("series")) or {}).get("unit") or "—")
        indicators = (sources.get("world_bank") or {}).get("indicators") or {}
        return str((indicators.get(spec.get("indicator")) or {}).get("unit") or "—")

    return unit(pair["a"]), unit(pair["b"])


def _render_loaded_summary(data: dict) -> None:
    cols = st.columns(2)
    for col, side in zip(cols, ("a", "b")):
        meta = data[f"meta_{side}"]
        with col:
            with st.container(border=True):
                st.markdown(f"**Nguồn {side.upper()} · {escape(_source_name(meta))}**")
                st.caption(meta.get("file") or "tệp tải lên")
                m1, m2 = st.columns(2)
                m1.metric("Số hàng", f"{len(data[side]):,}")
                m2.metric("SHA-256", _sha(meta.get("sha256", "")))
                st.caption(f"Riêng tư: {meta.get('privacy', '—')}")


def _load_sample(pair_id: str) -> None:
    pair = load_sample_pair(pair_id, mapped=False, manifest_path=SAMPLES_MANIFEST_PATH)
    side_meta = pair["meta"]["sides"]
    st.session_state.data = {
        "kind": "sample", "pair_id": pair_id,
        "label": pair["meta"]["label"], "indicator": pair["meta"]["indicator"],
        "a": pair["a"], "b": pair["b"],
        "meta_a": {**side_meta["a"], "privacy": "Dữ liệu công khai, đã quét riêng tư."},
        "meta_b": {**side_meta["b"], "privacy": "Dữ liệu công khai, đã quét riêng tư."},
    }
    _clear_mapping_state()
    st.session_state.mapping = {}
    st.session_state.normalized = None
    st.session_state.raw = None
    st.session_state.result = None
    _reset_result_view()
    _auto_map_loaded(st.session_state.data)
    _log("load_sample", {"pair_id": pair_id, "rules_version": RULES["version"]})


def _clear_mapping_state() -> None:
    for key in list(st.session_state.keys()):
        if key.startswith(("map_", "scheme_", "unit_", "pending_map_", "ai_note_")):
            del st.session_state[key]
    st.session_state.pop("mapping_confirmed", None)


def _synonym_mapping(data: dict, side: str) -> dict[str, str]:
    mapping = synonym_suggest([str(c) for c in data[side].columns])
    if data.get("kind") == "sample":
        # Cặp mẫu dùng indicator chung của cặp và bỏ dimensions để khóa ghép không lệch.
        mapping.pop("indicator", None)
        mapping.pop("dimensions", None)
    return mapping


def _auto_map_loaded(data: dict) -> None:
    """Tự gợi ý ánh xạ ngay sau khi nạp; không chặn nếu AI lỗi hoặc thiếu key."""
    mapping_state: dict[str, dict[str, str]] = {}
    for side in ("a", "b"):
        headers = [str(c) for c in data[side].columns]
        meta = data[f"meta_{side}"]
        if data.get("kind") == "sample":
            suggestion = {
                "mapping": _synonym_mapping(data, side),
                "code_scheme": meta.get("code_scheme", "auto"),
                "source": "sample",
                "notes": "Cột mẫu giữ nguyên tên gốc trong file CSV.",
                "meta": {"model": "—", "prompt_version": "—"},
            }
        else:
            try:
                suggestion = ai.suggest_mapping(
                    headers, data[side].head(5).astype(str).to_dict("records"),
                )
            except Exception as exc:  # noqa: BLE001 - lỗi gợi ý không được chặn nạp file
                suggestion = {
                    "mapping": synonym_suggest(headers),
                    "code_scheme": suggest_code_scheme(headers),
                    "source": "fallback",
                    "notes": f"Lỗi gợi ý ánh xạ ({type(exc).__name__}); giữ mặc định để sửa thủ công.",
                    "meta": {"model": "—", "prompt_version": "—"},
                }
        raw_mapping = suggestion.get("mapping") or {}
        cleaned = {role: raw_mapping[role] for role in ROLES if raw_mapping.get(role) in headers}
        scheme = suggestion.get("code_scheme")
        if scheme not in SCHEME_OPTIONS:
            scheme = meta.get("code_scheme") if meta.get("code_scheme") in SCHEME_OPTIONS else "auto"
        suggestion = {
            **suggestion,
            "mapping": cleaned,
            "code_scheme": scheme,
            "unit": meta.get("unit") or UNIT_UNKNOWN,
        }
        mapping_state[side] = cleaned
        st.session_state[f"pending_map_{side}"] = suggestion
        st.session_state[f"ai_note_{side}"] = suggestion
    st.session_state.mapping = mapping_state


# ---------------------------------------------------------------- màn hình 1
def screen_load() -> None:
    st.header("1. Nạp dữ liệu")
    ui.stepper(1)
    st.caption(
        "Chọn một cặp dữ liệu mẫu để xem nhanh, hoặc tải hai bảng CSV của bạn. "
        "Hệ thống kiểm tra dữ liệu cá nhân trước khi xử lý."
    )
    mode = st.radio(
        "Nguồn dữ liệu", ["Dùng dữ liệu mẫu", "Tải file của tôi"],
        horizontal=True, key="load_mode",
    )

    if mode == "Dùng dữ liệu mẫu":
        cards = [
            ("pair2", "Demo chính · Hai nguồn khác đơn vị", True),
            ("pair1", "Demo bổ sung · Hai nguồn cùng đơn vị", False),
        ]
        for col, (pair_id, heading, is_main) in zip(st.columns(2), cards):
            pair = _load_config()["pairs"][pair_id]
            unit_a, unit_b = _pair_units(pair_id)
            with col:
                with st.container(border=True):
                    st.markdown(f"**{heading}**")
                    st.caption(pair["label_vi"])
                    st.write(f"Chỉ tiêu **{pair['indicator']}** · A = `{unit_a}` · B = `{unit_b}`")
                    st.caption(pair.get("note", ""))
                    label = "Nạp demo khác đơn vị" if pair_id == "pair2" else "Nạp cặp cùng đơn vị"
                    if st.button(
                        label, type="primary" if is_main else "secondary",
                        key=f"load_{pair_id}", width="stretch",
                    ):
                        _load_sample(pair_id)
                        st.success(f"Đã nạp {pair_id} và tự động gợi ý ánh xạ cột.")
    else:
        uploads: dict[str, object] = {}
        for col, side, source_name in zip(
            st.columns(2), ("A", "B"), ("UN SDG", "World Bank")
        ):
            with col:
                with st.container(border=True):
                    st.markdown(f"**Nguồn {side} · {source_name}**")
                    uploads[side] = st.file_uploader(
                        f"Tệp CSV nguồn {side}", type="csv", key=f"file_{side.lower()}"
                    )
        if st.button("Nạp hai file", type="primary", key="load_upload"):
            file_a, file_b = uploads["A"], uploads["B"]
            if not file_a or not file_b:
                st.warning("Cần chọn đủ hai file CSV.")
            else:
                loaded: dict[str, tuple[pd.DataFrame, dict]] = {}
                for side, upload in (("A", file_a), ("B", file_b)):
                    try:
                        df, meta = scan_upload(upload.getvalue(), upload.name)
                        loaded[side] = (df, meta)
                    except privacy.PrivacyError as exc:
                        st.error(f"Nguồn {side} bị từ chối vì dữ liệu cá nhân:")
                        st.dataframe(pd.DataFrame(exc.findings))
                    except LoadError as exc:
                        st.error(f"Nguồn {side}: {exc}")
                if len(loaded) == 2:
                    st.session_state.data = {
                        "kind": "upload", "pair_id": None, "label": "Tệp người dùng",
                        "indicator": "UNKNOWN",
                        "a": loaded["A"][0], "b": loaded["B"][0],
                        "meta_a": {
                            **loaded["A"][1],
                            "privacy": "ĐẠT – không thấy email/số điện thoại/tên người.",
                        },
                        "meta_b": {
                            **loaded["B"][1],
                            "privacy": "ĐẠT – không thấy email/số điện thoại/tên người.",
                        },
                    }
                    _clear_mapping_state()
                    st.session_state.mapping = {}
                    st.session_state.normalized = None
                    st.session_state.raw = None
                    st.session_state.result = None
                    _reset_result_view()
                    _log("load_upload", {
                        "sha_a": loaded["A"][1]["sha256"], "sha_b": loaded["B"][1]["sha256"],
                        "rows_a": loaded["A"][1]["rows"], "rows_b": loaded["B"][1]["rows"],
                    })
                    with st.spinner("Đang tự động ánh xạ cột bằng AI…"):
                        _auto_map_loaded(st.session_state.data)
                    st.success("Đã nạp hai file an toàn và tự động gợi ý ánh xạ cột.")

    data = st.session_state.data
    if data:
        st.subheader("Thông tin đã nạp")
        st.caption(data["label"])
        _render_loaded_summary(data)
        st.info(
            f"Giới hạn file: {MAX_FILE_MB} MB. Tệp có dữ liệu cá nhân bị chặn trước khi gửi AI. "
            "Khi ánh xạ, chỉ tên cột và tối đa 5 dòng mẫu được gửi tới AI; khi phát hiện, "
            "dữ liệu đã ánh xạ (giữ nguyên giá trị gốc) được gửi tới AI."
        )
        if st.button("Tiếp: Kiểm tra ánh xạ →", type="primary", key="go_mapping"):
            _go_to("2. Ánh xạ & đơn vị")


# ---------------------------------------------------------------- màn hình 2
def screen_mapping() -> None:
    st.header("2. Ánh xạ & đơn vị")
    ui.stepper(2)
    data = st.session_state.data
    if not data:
        st.info("Hãy nạp dữ liệu ở bước 1.")
        if st.button("← Quay lại nạp dữ liệu", key="mapping_back_load"):
            _go_to("1. Nạp dữ liệu")
        return

    # Gợi ý AI được áp dụng trước khi tạo widget, vì Streamlit cấm sửa state của widget đã tạo.
    for side in ("a", "b"):
        pending = st.session_state.pop(f"pending_map_{side}", None)
        if pending:
            st.session_state.mapping[side] = pending["mapping"]
            st.session_state[f"ai_note_{side}"] = pending
            for role in ROLES:
                st.session_state[f"map_{side}_{role}"] = pending["mapping"].get(role, "")
            st.session_state[f"scheme_{side}"] = pending.get("code_scheme", "auto")
            st.session_state[f"unit_{side}"] = pending.get("unit") or UNIT_UNKNOWN

    defaults = st.session_state.mapping or {
        side: _synonym_mapping(data, side) for side in ("a", "b")
    }
    if not st.session_state.mapping:
        st.session_state.mapping = defaults

    st.caption(
        "Kiểm tra cột mà hệ thống đã tự đoán cho từng nguồn, chọn đơn vị khai báo, "
        "rồi xác nhận để chạy kiểm tra."
    )
    st.info(
        "Dữ liệu đã ánh xạ sẽ được gửi tới AI để phát hiện lỗi khi bấm chạy; "
        "không có bước xác nhận gửi AI riêng. Tệp có dữ liệu cá nhân đã bị chặn từ bước 1. "
        "Nếu còn ô ánh xạ trống, hệ thống vẫn chạy và báo cảnh báo mức bảng/cột."
    )

    sides: dict[str, dict] = {}
    for col, side in zip(st.columns(2, gap="large"), ("a", "b")):
        with col:
            with st.container(border=True):
                meta = data[f"meta_{side}"]
                headers = [str(c) for c in data[side].columns]
                default = defaults.get(side, {})
                st.subheader(f"Nguồn {side.upper()} · {_source_name(meta)}")
                st.caption(
                    f"{meta.get('file', 'tệp tải lên')} • {len(data[side]):,} hàng • "
                    f"SHA {_sha(meta.get('sha256', ''))}"
                )

                chosen: dict[str, str] = {}
                for role in ROLES:
                    options = [""] + headers
                    index_default = options.index(default[role]) if default.get(role) in options else 0
                    extra = {} if f"map_{side}_{role}" in st.session_state else {"index": index_default}
                    chosen[role] = st.selectbox(
                        ui.ROLE_LABELS[role], options, key=f"map_{side}_{role}",
                        format_func=lambda value: value or "— Chưa chọn —", **extra,
                    )

                scheme_default = meta.get("code_scheme", "auto")
                if scheme_default not in SCHEME_OPTIONS:
                    scheme_default = "auto"
                scheme_extra = (
                    {} if f"scheme_{side}" in st.session_state
                    else {"index": SCHEME_OPTIONS.index(scheme_default)}
                )
                code_scheme = st.selectbox(
                    "Kiểu mã địa phương", SCHEME_OPTIONS, key=f"scheme_{side}",
                    format_func=lambda value: ui.SCHEME_LABELS.get(value, value), **scheme_extra,
                )
                unit_default = meta.get("unit") or UNIT_UNKNOWN
                unit_extra = {} if f"unit_{side}" in st.session_state else {"value": unit_default}
                unit_value = st.text_input(
                    "Đơn vị khai báo", key=f"unit_{side}",
                    help="Ví dụ: PERCENT, PER_100_POP, COUNT. Để trống hệ thống dùng UNIT_UNKNOWN.",
                    **unit_extra,
                )

                missing = [role for role in CORE_ROLES if not chosen.get(role)]
                if missing:
                    missing_labels = ", ".join(ui.ROLE_LABELS[role] for role in missing)
                    st.warning(
                        f"Còn thiếu cột cốt lõi: {missing_labels}. Vẫn chạy được; "
                        "hệ thống sẽ báo SCHEMA_COLUMN mức bảng/cột."
                    )

                if st.button(
                    f"Gợi ý ánh xạ bằng AI ({side.upper()})",
                    key=f"ai_map_{side}", width="stretch",
                ):
                    with st.spinner("Đang hỏi…"):
                        suggestion = ai.suggest_mapping(headers, _sample_rows(data[side], 5))
                    if data.get("kind") == "sample":
                        suggestion["mapping"].pop("indicator", None)
                        suggestion["mapping"].pop("dimensions", None)
                    suggestion = {**suggestion, "unit": unit_value.strip() or UNIT_UNKNOWN}
                    st.session_state[f"pending_map_{side}"] = suggestion
                    st.rerun()
                note = st.session_state.get(f"ai_note_{side}")
                if note:
                    st.caption(
                        f"Nguồn gợi ý: {_source_label(note.get('source'))} • "
                        f"model {note.get('meta', {}).get('model', '—')} • "
                        f"prompt v{note.get('meta', {}).get('prompt_version', '—')} • "
                        f"{note.get('notes', '')}"
                    )

                sides[side] = {
                    "mapping": chosen, "code_scheme": code_scheme,
                    "unit": unit_value.strip() or UNIT_UNKNOWN,
                }

    unit_info = ui.compare_units(sides["a"]["unit"], sides["b"]["unit"])
    st.markdown(ui.callout(unit_info["title"], unit_info["body"], unit_info["tone"]), unsafe_allow_html=True)

    confirmed = st.checkbox(
        "Tôi đã kiểm tra và xác nhận ánh xạ cột, kiểu mã và đơn vị ở cả hai nguồn.",
        key="mapping_confirmed",
    )
    btn_cols = st.columns(2)
    with btn_cols[0]:
        if st.button("← Quay lại nạp dữ liệu", key="back_load", width="stretch"):
            _go_to("1. Nạp dữ liệu")
    with btn_cols[1]:
        run_clicked = st.button(
            "Chạy kiểm tra chất lượng", type="primary", disabled=not confirmed,
            key="run_detect", width="stretch",
        )

    if run_clicked:
        issues: list[dict] = []
        frames = {}
        raw_frames = {}
        for side in ("a", "b"):
            spec = sides[side]
            filename = data[f"meta_{side}"].get("file", f"{side}.csv")
            try:
                raw = frame_from_mapping(
                    data[side], filename=filename,
                    source_id=side.upper(), mapping=spec["mapping"],
                    code_scheme=spec["code_scheme"], indicator_default=data["indicator"],
                    unit_default=spec["unit"],
                )
            except MappingError as exc:
                st.error(str(exc))
                return
            raw_frames[side] = raw
            frames[side] = normalize_frame(
                raw, code_scheme=spec["code_scheme"], indicator_default=data["indicator"],
                unit_default=spec["unit"],
            )
            issues.extend(schema_issues_for(side.upper(), filename, spec["mapping"]))
        use_ai = ai.available()
        spinner = ("Đang phát hiện lỗi bằng AI…" if use_ai
                   else "Đang chạy bộ quy tắc dự phòng…")
        progress_view = st.progress(0.0, text="Chuẩn bị phát hiện lỗi…")
        progress_state = {
            "done_chunks": 0, "total_chunks": 0, "done_rows": 0, "total_rows": 0,
        }

        def on_progress(done_chunks, total_chunks, done_rows, total_rows) -> None:
            progress_state.update(
                done_chunks=done_chunks, total_chunks=total_chunks,
                done_rows=done_rows, total_rows=total_rows,
            )
            progress_view.progress(
                done_chunks / total_chunks if total_chunks else 1.0,
                text=f"Đã xử lý {done_chunks}/{total_chunks} lô · {done_rows}/{total_rows} dòng",
            )

        with st.spinner(spinner):
            result = detect_with_ai(
                frames["a"], frames["b"], RULES,
                raw_a=raw_frames["a"], raw_b=raw_frames["b"],
                mapping_confirmed=True, schema_issues=issues,
                on_progress=on_progress,
            )
        if result.get("detector_source") != "ai":
            state = progress_state
            if not use_ai:
                progress_view.progress(
                    1.0,
                    text=(f"Bộ quy tắc dự phòng xử lý toàn bộ dữ liệu "
                          f"({state['total_rows']} dòng; không gọi AI)."),
                )
            elif state["done_chunks"]:
                progress_view.progress(
                    state["done_chunks"] / state["total_chunks"] if state["total_chunks"] else 1.0,
                    text=(f"Đã xử lý {state['done_chunks']}/{state['total_chunks']} lô · "
                          f"{state['done_rows']}/{state['total_rows']} dòng; "
                          "AI lỗi → chuyển quy tắc dự phòng."),
                )
            else:
                progress_view.progress(
                    0.0,
                    text=(f"AI lỗi trước lô đầu tiên (0/{state['total_chunks']} lô) "
                          "→ chuyển quy tắc dự phòng."),
                )
        st.session_state.result = result
        st.session_state.normalized = frames
        st.session_state.raw = raw_frames
        st.session_state.mapping = {side: sides[side]["mapping"] for side in ("a", "b")}
        _reset_result_view()
        _log("detect", {
            "rules_version": RULES["version"], "alert_count": len(result["alerts"]),
            "by_severity": result["stats"]["alerts_by_severity"],
            "detector_source": result.get("detector_source"),
            "ai_meta": result.get("ai_meta"),
            "mapping_issues": len(issues),
        })
        st.success(
            f"Đã chạy xong: {len(result['alerts'])} cảnh báo "
            f"(nguồn: {_source_label(result.get('detector_source'))})."
        )
        if result.get("detector_source") != "ai":
            st.warning(
                "AI không dùng được nên toàn bộ cảnh báo lần này do bộ quy tắc dự phòng sinh ra: "
                f"{result.get('ai_meta', {}).get('reason', 'không rõ lý do')}."
            )

    if st.session_state.get("result"):
        if st.button("Xem kết quả →", type="primary", key="go_results", width="stretch"):
            _go_to("3. Kết quả")


# ---------------------------------------------------------------- màn hình 3
def _set_result_group(group: str) -> None:
    st.session_state.result_group = group


def _alert_list_frame(alerts: list[dict]) -> pd.DataFrame:
    rows = []
    for alert in alerts:
        reason = explain_alert_rule(alert, RULES)["summary"]
        if len(reason) > 110:
            reason = reason[:107] + "…"
        rows.append({
            "Mức": str(alert["severity"]),
            "Loại lỗi": _rule_label(alert["rule_id"]),
            "Phạm vi": _scope(alert),
            "Lý do ngắn": reason,
        })
    return pd.DataFrame(rows)


def _render_alert_header(alert: dict, detector: str) -> None:
    source = alert.get("decision_source") or detector
    tone = "ai" if str(source) == "ai" else "rule"
    st.markdown(
        f"{ui.severity_badge(alert.get('severity'))} "
        f"{ui.pill(_source_label(source), tone)}",
        unsafe_allow_html=True,
    )
    st.markdown(
        f'<div class="sdg-detail-title">{escape(_rule_label(alert["rule_id"]))}</div>',
        unsafe_allow_html=True,
    )
    st.caption(
        f"{_scope(alert)} · {alert['alert_id']} · mã quy tắc {alert['rule_id']} "
        f"· quy tắc v{alert.get('rule_version', '—')}"
    )


def _render_why_fix(alert: dict) -> dict:
    explanation = explain_alert_rule(alert, RULES)
    st.markdown("**Vì sao cảnh báo này?**")
    for reason in explanation["reasons"]:
        st.markdown(f"- {reason}")
    st.markdown(f"**Nên làm gì?** {explanation['fix']}")
    return explanation


def _render_raw_section(alert: dict, raw_frames: dict) -> None:
    rule = alert.get("rule_id")
    evidence = alert.get("evidence") or {}
    by_side = _raw_rows_by_side(alert, raw_frames)

    if not (by_side["a"] or by_side["b"]):
        if rule == "UNIT_DECLARED_MISMATCH":
            units_a = ", ".join(str(x) for x in (evidence.get("units_a") or [])) or "—"
            units_b = ", ".join(str(x) for x in (evidence.get("units_b") or [])) or "—"
            indicator = evidence.get("indicator") or ", ".join(
                str(x) for x in (evidence.get("indicators") or []) if x
            ) or "—"
            for col, side, unit_text in zip(
                st.columns(2), ("A", "B"), (units_a, units_b)
            ):
                with col:
                    with st.container(border=True):
                        st.markdown(f"**Đơn vị khai báo · Nguồn {side}**")
                        st.markdown(
                            ui.kv_html([("Chỉ tiêu", indicator), (f"Đơn vị {side}", unit_text)]),
                            unsafe_allow_html=True,
                        )
            return
        if rule == "SCHEMA_COLUMN":
            side = evidence.get("side") or "?"
            role = evidence.get("role") or "?"
            role_label = ui.ROLE_LABELS.get(role, role)
            st.caption(
                f"Cảnh báo ở mức bảng/cột: nguồn {side} thiếu cột cho vai trò "
                f"“{role_label}”; không gắn với một hàng dữ liệu cụ thể."
            )
        else:
            st.caption("Cảnh báo ở mức bảng/cột, không có hàng gốc riêng.")
        return

    for col, side in zip(st.columns(2), ("a", "b")):
        rows = by_side[side]
        with col:
            with st.container(border=True):
                st.markdown(f"**Nguồn {side.upper()}**")
                if rows:
                    for idx, row in enumerate(rows):
                        st.markdown(ui.raw_row_html(row), unsafe_allow_html=True)
                        if idx < len(rows) - 1:
                            st.divider()
                else:
                    if rule == "PERIOD_MISSING_ONE" and str(evidence.get("missing_in")).upper() == side.upper():
                        note = f"Không có hàng cho năm {alert.get('year')} ở nguồn này."
                    elif rule == "PERIOD_GAP_BOTH":
                        note = (
                            f"Không có hàng cho năm {alert.get('year')} ở nguồn này "
                            "(khoảng trống ở cả hai nguồn)."
                        )
                    else:
                        note = "Không có hàng được tham chiếu ở nguồn này."
                    st.caption(note)


def _render_numbers_section(alert: dict, result: dict) -> None:
    merged = result["merged"]
    if alert.get("iso3") is None:
        if alert.get("rule_id") == "UNIT_DECLARED_MISMATCH":
            st.caption("So sánh giá trị đang bị chặn cho chỉ tiêu này cho tới khi hai nguồn cùng đơn vị.")
        elif alert.get("rule_id") == "SCHEMA_COLUMN":
            st.caption("Lỗi cấu trúc/cột áp dụng cho cả bảng, không riêng một địa phương hay năm.")
        else:
            st.caption("Cảnh báo áp dụng cho cả chỉ tiêu/cột, không riêng một địa phương hay năm.")
        return
    hit = merged[(merged["iso3"] == alert["iso3"]) & (merged["year"] == alert["year"])]
    if hit.empty:
        st.caption("Không có dòng ghép tương ứng (khóa chỉ có ở một nguồn).")
        return
    row = hit.iloc[0]
    comparison = pd.DataFrame([
        {"Nguồn": "A", "Giá trị": row.get("value_a"), "Đơn vị": row.get("unit_a")},
        {"Nguồn": "B", "Giá trị": row.get("value_b"), "Đơn vị": row.get("unit_b")},
    ])
    st.dataframe(comparison, hide_index=True, width="stretch")
    if alert.get("rule_id") == "VALUE_DIFF":
        st.caption(f"Chênh lệch: {alert.get('evidence', {}).get('diff')}")
    st.caption(
        f"quality_flag: {row.get('quality_flag')} – {_labeled_reasons(row.get('quality_reason'))}"
    )


def _render_ai_explanation(alert: dict, key: str) -> None:
    if not st.button(
        "Viết lại giải thích bằng AI (tùy chọn)", key=key, width="stretch",
    ):
        return
    rule_meta = {
        "description": RULES["descriptions"].get(alert["rule_id"]),
        "thresholds": RULES["thresholds"],
    }
    with st.spinner("Đang hỏi…"):
        explanation_ai = ai.explain_alert(alert, rule_meta)
    _log("ai_explain", {
        "alert_id": alert["alert_id"], "source": explanation_ai["source"],
        "model": explanation_ai["meta"].get("model"),
    })
    st.info(explanation_ai["explanation"])
    st.write("Bước tiếp theo:", explanation_ai["next_step"])
    st.caption(
        f"Nguồn: {explanation_ai['source']} • model {explanation_ai['meta'].get('model', '—')} "
        f"• prompt v{explanation_ai['meta'].get('prompt_version', '—')}"
    )


def screen_results() -> None:
    st.header("3. Kết quả")
    ui.stepper(3)
    result = st.session_state.result
    if not result:
        st.info("Chưa có kết quả. Hãy xác nhận ánh xạ và chạy kiểm tra ở bước 2.")
        if st.button("← Quay lại ánh xạ", key="results_back_mapping"):
            _go_to("2. Ánh xạ & đơn vị")
        return
    stats = result["stats"]
    detector = result.get("detector_source") or "rule_fallback"
    ai_meta = result.get("ai_meta") or {}
    if detector == "ai":
        st.info(
            f"Bộ phát hiện: AI (model {ai_meta.get('model', '—')}, "
            f"prompt v{ai_meta.get('prompt_version', '—')}; "
            f"{ai_meta.get('chunks', 0)} lô – live {ai_meta.get('live', 0)}, "
            f"cache {ai_meta.get('cache', 0)}, quyết định đã lưu {ai_meta.get('recorded', 0)}). "
            "AI tự chọn loại cảnh báo và mức độ."
        )
    else:
        st.warning(
            f"Bộ phát hiện: quy tắc dự phòng ({ai_meta.get('reason', 'không rõ lý do')}). "
            "Toàn bộ cảnh báo trong lần chạy này do quy tắc sinh ra, không trộn với AI."
        )

    cols = st.columns(5)
    cols[0].metric("Cảnh báo", stats["alert_count"])
    cols[1].metric("BLOCK · Chặn", stats["alerts_by_severity"]["BLOCK"])
    cols[2].metric("REVIEW · Cần duyệt", stats["alerts_by_severity"]["REVIEW"])
    cols[3].metric("Ghép được (cả hai)", stats["both"])
    cols[4].metric("Mất nếu chỉ ghép khóa chung", stats["inner_loss_total"])

    alerts = result["alerts"]
    if not alerts:
        st.success("Không phát hiện cảnh báo nào.")
        return

    unit_alerts = [a for a in alerts if a["rule_id"] == "UNIT_DECLARED_MISMATCH"]
    if stats.get("comparison_blocked"):
        indicators = ", ".join(stats.get("blocked_indicators") or [])
        if unit_alerts:
            evidence = unit_alerts[0].get("evidence") or {}
            units_a = ", ".join(str(x) for x in (evidence.get("units_a") or [])) or "—"
            units_b = ", ".join(str(x) for x in (evidence.get("units_b") or [])) or "—"
            indicator = evidence.get("indicator") or indicators or "chỉ tiêu"
            title = f"Chưa thể so sánh giá trị {indicator} vì hai nguồn dùng đơn vị khác nhau"
            body = (
                f"Nguồn A = {units_a} · Nguồn B = {units_b}. Hệ thống vẫn kiểm tra "
                "thiếu kỳ và sai khóa; cảnh báo đơn vị ở mức BLOCK."
            )
        else:
            title = "Đang chặn so sánh giá trị"
            body = "Do lỗi cấu trúc/cột: " + (indicators or "lỗi schema/cột")
        st.markdown(ui.callout(title, body, "danger"), unsafe_allow_html=True)
        if unit_alerts:
            if st.button("Xem cảnh báo đơn vị", key="jump_unit_alert"):
                st.session_state.selected_alert_id = unit_alerts[0]["alert_id"]
                st.session_state.result_group = "unit"
                st.rerun()

    counts = {key: 0 for key in ui.CATEGORY_KEYS}
    counts["all"] = len(alerts)
    for alert in alerts:
        counts[ui.category_of(alert["rule_id"], RULES)] += 1
    active_group = st.session_state.get("result_group", "all")
    if active_group not in ui.CATEGORY_KEYS:
        active_group = "all"
        st.session_state.result_group = "all"
    st.markdown("**Lọc theo nhóm lỗi**")
    for col, key in zip(st.columns(len(ui.CATEGORY_KEYS)), ui.CATEGORY_KEYS):
        with col:
            st.button(
                f"{ui.CATEGORY_LABELS[key]} ({counts[key]})",
                key=f"grp_{key}",
                type="primary" if key == active_group else "secondary",
                on_click=_set_result_group, args=(key,), width="stretch",
            )

    with st.expander("Bộ lọc nâng cao", expanded=False):
        fcols = st.columns(4)
        rule_filter = fcols[0].multiselect(
            "Loại lỗi chi tiết", sorted({a["rule_id"] for a in alerts}),
            format_func=_rule_label, key="flt_rules",
        )
        sev_filter = fcols[1].multiselect(
            "Mức độ", SEVERITIES, key="flt_sev",
            format_func=lambda value: ui.SEVERITY_LABELS.get(value, value),
        )
        iso_filter = fcols[2].text_input("Quốc gia (ISO3)", key="flt_iso").strip().upper()
        year_filter = fcols[3].number_input(
            "Năm", min_value=0, max_value=2100, value=0, step=1, key="flt_year",
        )

    group = st.session_state.result_group
    shown = [
        a for a in alerts
        if (group == "all" or ui.category_of(a["rule_id"], RULES) == group)
        and (not rule_filter or a["rule_id"] in rule_filter)
        and (not sev_filter or a["severity"] in sev_filter)
        and (not iso_filter or str(a.get("iso3") or "").upper() == iso_filter)
        and (not year_filter or a.get("year") == year_filter)
    ]
    shown = _sorted_alerts(shown)
    st.caption(f"{len(shown)}/{len(alerts)} cảnh báo khớp bộ lọc.")
    if not shown:
        st.info("Không có cảnh báo nào khớp bộ lọc hiện tại.")
        return

    raw_frames = st.session_state.get("raw") or st.session_state.data or {}
    left, right = st.columns([5, 7], gap="large")
    with left:
        st.markdown("**Chọn cảnh báo để xem chi tiết**")
        table = _alert_list_frame(shown)
        event = st.dataframe(
            table, hide_index=True, width="stretch",
            height=min(38 * len(table) + 38, 560),
            on_select="rerun", selection_mode="single-row",
            key=f"alert_table_{st.session_state.result_version}",
        )
        selected_rows = _selected_rows(event)
        if selected_rows:
            row_index = selected_rows[0]
            if 0 <= row_index < len(shown):
                st.session_state.selected_alert_id = shown[row_index]["alert_id"]
        st.caption("Bấm một dòng trong bảng để đổi cảnh báo.")

    visible_ids = {a["alert_id"] for a in shown}
    selected_id = st.session_state.selected_alert_id
    if selected_id not in visible_ids:
        preferred = (
            [a for a in shown if a["rule_id"] == "UNIT_DECLARED_MISMATCH"]
            if stats.get("comparison_blocked") else []
        )
        selected_id = (preferred[0] if preferred else shown[0])["alert_id"]
        st.session_state.selected_alert_id = selected_id
    alert = next(a for a in shown if a["alert_id"] == selected_id)

    with right:
        with st.container(border=True):
            _render_alert_header(alert, detector)
            _render_why_fix(alert)
            st.markdown("**Hàng gốc hai nguồn**")
            st.caption("Giá trị giữ nguyên như file CSV; số dòng tính từ dòng tiêu đề.")
            _render_raw_section(alert, raw_frames)
            st.markdown("**Số liệu đối chiếu**")
            _render_numbers_section(alert, result)
            action_cols = st.columns(2)
            with action_cols[0]:
                if st.button(
                    "Duyệt cảnh báo này →", type="primary",
                    key=f"to_review_{alert['alert_id']}", width="stretch",
                ):
                    st.session_state.focus_alert_id = alert["alert_id"]
                    _go_to("4. Duyệt")
            with action_cols[1]:
                _render_ai_explanation(alert, key=f"ai_explain_{alert['alert_id']}")
            st.caption(
                "Nút AI chỉ viết lại lý do thành đoạn văn dài hơn; không bắt buộc để hiểu cảnh báo."
            )
            with st.expander("Bằng chứng kỹ thuật & ngưỡng"):
                st.caption(
                    f"Mã quy tắc {alert['rule_id']} · phiên bản {alert.get('rule_version', '—')} "
                    f"· nguồn quyết định {_source_label(alert.get('decision_source') or detector)}"
                )
                st.write("Mô tả quy tắc:", RULES["descriptions"].get(alert["rule_id"], ""))
                st.write("Ngưỡng trong cấu hình:")
                st.json(RULES["thresholds"])
                st.write("Bằng chứng:")
                st.json(alert.get("evidence") or {})

    st.divider()
    with st.expander("Bảng xếp hạng sau khi loại dòng lỗi", expanded=False):
        merged = result["merged"]
        blocked = merged[merged["quality_flag"].isin(["BLOCK", "MISSING"])]
        rankable = merged[~merged["quality_flag"].isin(["BLOCK", "MISSING"])].copy()
        rankable = rankable.sort_values("value_b", ascending=False)
        st.caption(f"Loại khỏi bảng xếp hạng: {len(blocked)} dòng (BLOCK hoặc MISSING).")
        st.dataframe(
            rankable[["iso3", "year", "value_a", "value_b", "quality_flag"]].head(50),
            hide_index=True, width="stretch",
        )
        dropped = blocked[["iso3", "year", "presence"]].copy()
        dropped["ly_do"] = [_labeled_reasons(r) for r in blocked["quality_reason"]]
        st.markdown("**Lý do các địa phương bị loại**")
        st.dataframe(dropped.head(200), hide_index=True, width="stretch")


# ---------------------------------------------------------------- màn hình 4
def _set_review_filter(value: str) -> None:
    st.session_state.review_filter = value


def _render_review_panel(alert: dict, result: dict, latest_review: dict | None) -> None:
    raw_frames = st.session_state.get("raw") or st.session_state.data or {}
    detector = result.get("detector_source") or "rule_fallback"
    with st.container(border=True):
        _render_alert_header(alert, detector)
        if latest_review:
            st.caption(
                f"Đã có quyết định: {latest_review['decision']} · "
                f"{latest_review['reviewer']} · {latest_review['reviewed_at']}"
            )
        _render_why_fix(alert)
        st.markdown("**Hàng gốc hai nguồn**")
        _render_raw_section(alert, raw_frames)

        decision = st.radio(
            "Quyết định", DECISIONS, horizontal=True,
            key=f"decision_{alert['alert_id']}",
        )
        reason = st.text_area(
            "Lý do (bắt buộc khi Bỏ qua)", key=f"reason_{alert['alert_id']}",
        )
        if st.button(
            "Ghi quyết định", type="primary",
            key=f"save_review_{alert['alert_id']}", width="stretch",
        ):
            reviewer = str(st.session_state.get("reviewer_name") or "").strip()
            if not reviewer:
                st.error("Bắt buộc nhập tên người duyệt.")
            elif decision == "Bỏ qua" and not reason.strip():
                st.error("Bỏ qua bắt buộc ghi lý do.")
            else:
                entry = {
                    "alert_id": alert["alert_id"], "rule_id": alert["rule_id"],
                    "severity": alert["severity"], "iso3": alert["iso3"], "year": alert["year"],
                    "decision": decision, "reason": reason.strip(), "reviewer": reviewer,
                    "decision_source": alert.get("decision_source") or detector,
                    "reviewed_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
                }
                st.session_state.reviews.append(entry)
                _log("review", {
                    k: entry[k] for k in ("alert_id", "decision", "reviewer", "decision_source")
                })
                st.session_state.review_flash = f"Đã ghi quyết định cho {alert['alert_id']}."
                if st.session_state.get("review_filter") == "pending":
                    reviewed_now = {r["alert_id"] for r in st.session_state.reviews}
                    all_ids = [a["alert_id"] for a in _sorted_alerts(result["alerts"])]
                    remaining = [aid for aid in all_ids if aid not in reviewed_now]
                    after = all_ids[all_ids.index(alert["alert_id"]) + 1:]
                    next_ids = [aid for aid in after if aid in remaining] or remaining
                    if next_ids:
                        st.session_state.focus_alert_id = next_ids[0]
                st.rerun()


def screen_review() -> None:
    st.header("4. Duyệt cảnh báo")
    ui.stepper(4)
    result = st.session_state.result
    if not result:
        st.info("Chưa có kết quả để duyệt. Hãy chạy kiểm tra ở bước 2.")
        if st.button("← Quay lại ánh xạ", key="review_back_mapping"):
            _go_to("2. Ánh xạ & đơn vị")
        return
    alerts = _sorted_alerts(result["alerts"])
    if not alerts:
        st.success("Không có cảnh báo cần duyệt.")
        return

    flash = st.session_state.pop("review_flash", None)
    if flash:
        st.success(flash)
    reviews = st.session_state.reviews
    reviewed_ids = {r["alert_id"] for r in reviews}
    latest_by_id = {r["alert_id"]: r for r in reviews}
    alert_ids = {a["alert_id"] for a in alerts}
    done_count = len(alert_ids & reviewed_ids)
    st.progress(
        done_count / len(alerts),
        text=f"Đã duyệt {done_count}/{len(alerts)} cảnh báo",
    )
    st.text_input("Tên người duyệt *", key="reviewer_name")

    filter_value = st.session_state.get("review_filter", "pending")
    if filter_value not in {"pending", "reviewed", "all"}:
        filter_value = "pending"
        st.session_state.review_filter = filter_value
    filter_options = [
        ("pending", "Chưa duyệt", len(alerts) - done_count),
        ("reviewed", "Đã duyệt", done_count),
        ("all", "Tất cả", len(alerts)),
    ]
    for col, (key, label, count) in zip(st.columns(3), filter_options):
        with col:
            st.button(
                f"{label} ({count})", key=f"rv_filter_{key}",
                type="primary" if filter_value == key else "secondary",
                on_click=_set_review_filter, args=(key,), width="stretch",
            )
    current_filter = st.session_state.review_filter
    if current_filter == "pending":
        queue = [a for a in alerts if a["alert_id"] not in reviewed_ids]
    elif current_filter == "reviewed":
        queue = [a for a in alerts if a["alert_id"] in reviewed_ids]
    else:
        queue = list(alerts)

    if current_filter == "pending" and not queue:
        st.success("Đã duyệt hết cảnh báo trong phiên này.")

    left, right = st.columns([5, 7], gap="large")
    with left:
        if queue:
            st.markdown("**Danh sách cần duyệt**")
            rows = []
            for alert in queue:
                latest = latest_by_id.get(alert["alert_id"])
                rows.append({
                    "Trạng thái": latest["decision"] if latest else "Chưa duyệt",
                    "Mức": str(alert["severity"]),
                    "Loại lỗi": _rule_label(alert["rule_id"]),
                    "Phạm vi": _scope(alert),
                })
            queue_frame = pd.DataFrame(rows)
            event = st.dataframe(
                queue_frame, hide_index=True, width="stretch",
                height=min(38 * len(queue_frame) + 38, 520),
                on_select="rerun", selection_mode="single-row",
                key=(
                    f"review_queue_{st.session_state.result_version}_"
                    f"{current_filter}_{len(reviews)}"
                ),
            )
            selected_rows = _selected_rows(event)
            if selected_rows:
                row_index = selected_rows[0]
                if 0 <= row_index < len(queue):
                    st.session_state.focus_alert_id = queue[row_index]["alert_id"]
            st.caption("Bấm một dòng trong danh sách để duyệt cảnh báo đó.")
        elif current_filter == "reviewed":
            st.info("Chưa có cảnh báo nào được duyệt.")

    if queue:
        visible_ids = {a["alert_id"] for a in queue}
        focus_id = st.session_state.focus_alert_id
        if focus_id not in visible_ids:
            focus_id = queue[0]["alert_id"]
            st.session_state.focus_alert_id = focus_id
        selected_alert = next(a for a in queue if a["alert_id"] == focus_id)
        with right:
            _render_review_panel(selected_alert, result, latest_by_id.get(focus_id))

    if reviews:
        st.subheader("Danh sách đã duyệt")
        reviewed = pd.DataFrame(reviews)
        reviewed["loai_loi"] = [_rule_label(r) for r in reviewed["rule_id"]]
        st.dataframe(reviewed.drop(columns=["rule_id"]), hide_index=True, width="stretch")
        review_df = pd.DataFrame(reviews)
        st.download_button(
            "Tải danh sách cần duyệt (CSV)",
            privacy.safe_export(review_df, columns=privacy.REVIEW_EXPORT_COLUMNS),
            file_name="review_queue.csv", mime="text/csv",
        )

    st.subheader("Xuất bảng ghép")
    st.download_button(
        "Tải bảng ghép kèm quality_flag (CSV)",
        privacy.safe_export(result["merged"]),
        file_name="merged_quality.csv", mime="text/csv",
    )


def _detector_rows_ui(sources: dict) -> list[dict]:
    rows = [{"Lần chạy": "baseline", **(sources.get("baseline") or {})}]
    for key in ("tuning", "eval"):
        for seed, info in (sources.get(key) or {}).items():
            rows.append({"Lần chạy": f"{key} {seed}", **info})
    out = []
    for row in rows:
        meta = row.get("ai_meta") or {}
        out.append({
            "Lần chạy": row["Lần chạy"],
            "Nguồn": _source_label(row.get("detector_source")),
            "Model": meta.get("model", "—"),
            "Prompt": meta.get("prompt_version", "—"),
            "Số lô": meta.get("chunks"),
            "Live": meta.get("live", 0),
            "Cache": meta.get("cache", 0),
            "Đã lưu": meta.get("recorded", 0),
            "Lý do fallback": meta.get("reason", ""),
        })
    return out


# ---------------------------------------------------------------- màn hình 5
def screen_evaluation() -> None:
    st.header("5. Đánh giá")
    st.write("Bộ tiêm lỗi dùng seed 1–3 để hiệu chỉnh và seed 101–105 để đánh giá. "
             "AI quyết định phát hiện trên dữ liệu thô và quyết định được lưu theo seed để tái lập; "
             "bộ phát hiện không đọc ground truth.")
    if st.button("Chạy bộ tiêm lỗi và tính chỉ số", type="primary"):
        with st.spinner("Đang tiêm lỗi và chấm điểm (lần đầu có thể gọi AI, mất vài phút)…"):
            metrics = run_all()
        st.session_state.metrics = metrics
        _log("evaluation", {"rules_version": metrics["rules_version"],
                            "eval_seeds": metrics["eval_seeds"],
                            "detector_sources": metrics.get("detector_sources")})
        st.success("Đã chạy đánh giá và ghi reports/rai_report.md.")

    metrics = st.session_state.get("metrics")
    if not metrics:
        path = ROOT / "reports" / "metrics.json"
        if path.exists():
            metrics = json.loads(path.read_text(encoding="utf-8"))
        else:
            st.info("Chưa có kết quả. Bấm nút để chạy, hoặc chạy `python scripts/run_eval.py`.")
            return

    st.caption(f"Quy tắc v{metrics['rules_version']} • seed đánh giá {metrics['eval_seeds']} "
               f"• seed hiệu chỉnh {metrics['tuning_seeds']}")
    detector_sources = metrics.get("detector_sources") or {}
    if detector_sources:
        st.subheader("Nguồn quyết định phát hiện")
        st.dataframe(pd.DataFrame(_detector_rows_ui(detector_sources)),
                     hide_index=True, width="stretch")

    st.subheader("Hợp lệ, tin cậy")
    st.dataframe(_metrics_table(metrics["groups"]), hide_index=True, width="stretch")
    st.caption("Cảnh báo có sẵn trên dữ liệu sạch (không tính TP/FP): "
               f"{metrics['preexisting']['total']} – "
               + ", ".join(f"{_rule_label(k)}: {v}"
                           for k, v in metrics['preexisting']['by_rule'].items()))

    st.subheader("Công bằng theo nhóm đầy đủ dữ liệu")
    fair_rows = [
        {"Nhóm": k, **{kk: v[kk] for kk in ("tp", "fp", "fn", "tn", "n_gt", "n_keys")},
         "Precision": v["precision"], "Recall": v["recall"], "FPR": v["fpr"],
         "CI precision": v["precision_ci"], "CI recall": v["recall_ci"], "CI FPR": v["fpr_ci"]}
        for k, v in metrics["fairness"].items()
    ]
    st.dataframe(pd.DataFrame(fair_rows), hide_index=True, width="stretch")

    st.subheader("Bảo mật, chống chịu")
    st.dataframe(pd.DataFrame(metrics["robustness"]), hide_index=True, width="stretch")
    st.subheader("Riêng tư")
    st.dataframe(pd.DataFrame(metrics["privacy"]), hide_index=True, width="stretch")

    st.subheader("An toàn, giải thích, trách nhiệm")
    safety = metrics["safety"]
    explain = metrics["explainability"]
    st.write(f"Gắn cờ địa phương thiếu dữ liệu: **{safety['flagged']}/{safety['true_missing']}** "
             f"({safety['ratio']:.1%}).")
    st.write(f"Cảnh báo truy được về hàng gốc: **{explain['traceable']}/{explain['row_level']}** "
             f"({explain['ratio']:.1%}); cảnh báo mức bảng: {explain['global']}.")
    st.write(f"Nhật ký append-only: {metrics['audit']['events']} sự kiện; thử sửa: {metrics['audit']['mutation']}.")

    st.subheader("Hạn chế")
    st.markdown(
        "- Hai nguồn Internet/băng rộng đều do ITU cung cấp nên không độc lập.\n"
        "- Bộ tiêm lỗi chỉ dựa trên cặp 1 và các kiểu lỗi tổng hợp.\n"
        "- Nhóm công bằng chia theo độ đầy đủ dữ liệu, không theo thu nhập hay vùng.\n"
        "- AI có thể bỏ sót/báo nhầm; lỗi AI hoặc cảnh báo không hợp lệ khiến cả lần chạy chuyển sang quy tắc dự phòng.\n"
        "- A và B có thể trùng khóa do lỗi mã; các cảnh báo dây chuyền được báo riêng."
    )
    st.caption("Báo cáo đầy đủ: reports/rai_report.md")

    with st.expander("Nhật ký kiểm toán"):
        try:
            events = pd.DataFrame(audit.read_events())
            st.dataframe(events.tail(100), hide_index=True, width="stretch")
        except Exception as exc:  # noqa: BLE001
            st.warning(f"Không đọc được nhật ký: {exc}")


def screen_docs() -> None:
    if not (ROOT / "static" / "index.html").exists():
        st.header("6. Tài liệu")
        st.warning("Chưa có bản web tĩnh. Chạy: python scripts/build_docs.py")
        return

    st.html(
        "<script>window.open('https://sdg-data-quality-auditor-for-multi-source-joins.wasmer.app/index.html', '_blank');</script>",
        unsafe_allow_javascript=True,
    )
    # cho iframe cao gần bằng màn hình: canh lại padding và đặt chiều cao khung chứa
    # (Streamlit chỉ tự đo chiều cao với srcdoc, không đo được URL)
    st.markdown(
        "<style>"
        "div[data-testid='stMainBlockContainer']{padding-top:4rem;padding-bottom:1rem;}"
        "div[data-testid='stElementContainer']:has(iframe[data-testid='stIFrame'])"
        "{height:calc(100vh - 5rem)!important;}"
        "iframe[data-testid='stIFrame']{height:100%!important;}"
        "</style>",
        unsafe_allow_html=True,
    )
    st.sidebar.link_button("Mở tài liệu toàn màn hình", "https://sdg-data-quality-auditor-for-multi-source-joins.wasmer.app/index.html")
    # trang tự chứa nav + Mermaid; phục vụ bởi server.enableStaticServing (.streamlit/config.toml)
    st.iframe("https://sdg-data-quality-auditor-for-multi-source-joins.wasmer.app/index.html", height=900, alt="Tài liệu dự án dạng web")


WORKFLOW_PAGES = {
    "1. Nạp dữ liệu": screen_load,
    "2. Ánh xạ & đơn vị": screen_mapping,
    "3. Kết quả": screen_results,
    "4. Duyệt": screen_review,
}
EXTRA_PAGES = {
    "5. Đánh giá": screen_evaluation,
    "6. Tài liệu": screen_docs,
}
PAGES = {**WORKFLOW_PAGES, **EXTRA_PAGES}


def _on_nav_main() -> None:
    st.session_state.nav_extra = None


def _on_nav_extra() -> None:
    st.session_state.nav_page = None


pending_page = st.session_state.pop("_goto_page", None)
if pending_page:
    if pending_page in WORKFLOW_PAGES:
        st.session_state.nav_page = pending_page
        st.session_state.nav_extra = None
    elif pending_page in EXTRA_PAGES:
        st.session_state.nav_extra = pending_page
        st.session_state.nav_page = None

st.sidebar.title("SDG 17 · DQ")
st.sidebar.caption("Kiểm tra chất lượng dữ liệu khi ghép hai nguồn")
page_main = st.sidebar.radio(
    "Quy trình", list(WORKFLOW_PAGES), key="nav_page", index=None, on_change=_on_nav_main,
)
st.sidebar.divider()
page_extra = st.sidebar.radio(
    "Nâng cao", list(EXTRA_PAGES), key="nav_extra", index=None, on_change=_on_nav_extra,
)
st.sidebar.divider()
if ai.available():
    st.sidebar.success(f"AI: {ai.api_config()['model']}")
else:
    st.sidebar.warning("AI: không có key – dùng phương án dự phòng")
st.sidebar.caption(f"Quy tắc v{RULES['version']}")
page = page_main or page_extra or "1. Nạp dữ liệu"
PAGES[page]()
