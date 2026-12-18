"""Ứng dụng Streamlit 5 màn hình cho kiểm tra chất lượng dữ liệu SDG 17."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

from src import ai, audit, privacy  # noqa: E402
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

st.set_page_config(page_title="SDG 17 – Kiểm tra chất lượng dữ liệu", layout="wide")

for key, default in {
    "data": None, "mapping": {}, "result": None, "normalized": None, "raw": None,
    "reviews": [],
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


def _alert_frame(alerts: list[dict]) -> pd.DataFrame:
    return pd.DataFrame([
        {
            "alert_id": a["alert_id"],
            "loai_loi": _rule_label(a["rule_id"]),
            "severity": a["severity"],
            "iso3": a["iso3"],
            "year": a["year"],
            "source_file": a["source_file"],
            "source_row": a["source_row"],
            "nguon": _source_label(a.get("decision_source")),
            "ly_do": explain_alert_rule(a, RULES)["summary"],
        }
        for a in alerts
    ])


def _metrics_table(groups: dict) -> pd.DataFrame:
    rows = []
    for name, s in groups.items():
        rows.append({
            "Nhóm": name, "TP": s["tp"], "FP": s["fp"], "FN": s["fn"],
            "Precision": s["precision"], "Recall": s["recall"], "F1": s["f1"],
            "Precision min–max": f"{s.get('precision_min')} – {s.get('precision_max')}",
            "Recall min–max": f"{s.get('recall_min')} – {s.get('recall_max')}",
        })
    return pd.DataFrame(rows)


def _sample_rows(df: pd.DataFrame, limit: int = 5) -> list[dict]:
    return df.head(limit).astype(str).to_dict("records")


def _clear_mapping_state() -> None:
    for key in list(st.session_state.keys()):
        if key.startswith(("map_", "scheme_", "unit_", "pending_map_", "ai_note_")):
            del st.session_state[key]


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
    mode = st.radio("Cách nạp", ["Cặp mẫu có sẵn", "Tải hai file CSV"], horizontal=True)

    if mode == "Cặp mẫu có sẵn":
        pair_id = st.selectbox("Cặp dữ liệu", ["pair1", "pair2"])
        st.caption(_pair_label(pair_id))
        if st.button("Nạp cặp mẫu", type="primary"):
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
            st.session_state.result = None
            st.session_state.normalized = None
            st.session_state.raw = None
            _auto_map_loaded(st.session_state.data)
            _log("load_sample", {"pair_id": pair_id, "rules_version": RULES["version"]})
            st.success(f"Đã nạp {pair_id} và tự động gợi ý ánh xạ cột.")
    else:
        col_a, col_b = st.columns(2)
        file_a = col_a.file_uploader("Nguồn A (CSV)", type="csv", key="file_a")
        file_b = col_b.file_uploader("Nguồn B (CSV)", type="csv", key="file_b")
        if st.button("Nạp hai file", type="primary"):
            if not file_a or not file_b:
                st.warning("Cần chọn đủ hai file CSV.")
            else:
                loaded = {}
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
                        "meta_a": {**loaded["A"][1], "privacy": "ĐẠT – không thấy email/số điện thoại/tên người."},
                        "meta_b": {**loaded["B"][1], "privacy": "ĐẠT – không thấy email/số điện thoại/tên người."},
                    }
                    _clear_mapping_state()
                    st.session_state.mapping = {}
                    st.session_state.result = None
                    st.session_state.normalized = None
                    st.session_state.raw = None
                    _log("load_upload", {"sha_a": loaded["A"][1]["sha256"],
                                         "sha_b": loaded["B"][1]["sha256"],
                                         "rows_a": loaded["A"][1]["rows"],
                                         "rows_b": loaded["B"][1]["rows"]})
                    with st.spinner("Đang tự động ánh xạ cột bằng AI…"):
                        _auto_map_loaded(st.session_state.data)
                    st.success("Đã nạp hai file an toàn và tự động gợi ý ánh xạ cột.")

    data = st.session_state.data
    if data:
        st.subheader("Thông tin đã nạp")
        st.caption(data["label"])
        cols = st.columns(4)
        cols[0].metric("Số hàng A", f"{len(data['a']):,}")
        cols[1].metric("Số hàng B", f"{len(data['b']):,}")
        cols[2].metric("SHA-256 A", _sha(data["meta_a"].get("sha256", "")))
        cols[3].metric("SHA-256 B", _sha(data["meta_b"].get("sha256", "")))
        st.write("Kiểm tra riêng tư:", data["meta_a"]["privacy"], "|", data["meta_b"]["privacy"])
        st.info(f"Giới hạn file: {MAX_FILE_MB} MB. Tệp có dữ liệu cá nhân bị chặn trước khi gửi AI. "
                "Khi ánh xạ, chỉ tên cột và tối đa 5 dòng mẫu được gửi tới AI; khi phát hiện, "
                "dữ liệu đã ánh xạ (giữ nguyên giá trị gốc) được gửi tới AI.")


def _pair_label(pair_id: str) -> str:
    import yaml

    cfg = yaml.safe_load((ROOT / "config" / "sources.yaml").read_text(encoding="utf-8"))
    return cfg["pairs"][pair_id]["label_vi"]


# ---------------------------------------------------------------- màn hình 2
def screen_mapping() -> None:
    st.header("2. Ánh xạ cột và đơn vị")
    data = st.session_state.data
    if not data:
        st.info("Hãy nạp dữ liệu ở màn hình 1.")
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

    st.info("Dữ liệu đã ánh xạ sẽ được gửi tới AI để phát hiện lỗi khi bấm chạy; "
            "không có bước xác nhận gửi AI riêng. Tệp có dữ liệu cá nhân đã bị chặn từ màn hình 1. "
            "Nếu còn ô ánh xạ trống, hệ thống vẫn chạy và báo cảnh báo mức bảng/cột.")

    sides = {}
    columns = st.columns(2)
    for index, side in enumerate(("a", "b")):
        with columns[index]:
            label = f"Nguồn {side.upper()}"
            st.subheader(label)
            meta = data[f"meta_{side}"]
            headers = [str(c) for c in data[side].columns]
            default = defaults.get(side, {})
            st.caption(f"{meta.get('file', 'tệp tải lên')} • {len(data[side]):,} hàng • SHA {_sha(meta.get('sha256',''))}")

            chosen: dict[str, str] = {}
            st.caption("Chọn cột trong file CSV:")
            for role in ROLES:
                options = [""] + headers
                index_default = options.index(default[role]) if default.get(role) in options else 0
                extra = {} if f"map_{side}_{role}" in st.session_state else {"index": index_default}
                chosen[role] = st.selectbox(
                    "Chọn cột trong file CSV", options, key=f"map_{side}_{role}",
                    label_visibility="collapsed", **extra,
                )

            scheme_default = meta.get("code_scheme", "auto")
            if scheme_default not in SCHEME_OPTIONS:
                scheme_default = "auto"
            scheme_extra = {} if f"scheme_{side}" in st.session_state else {"index": SCHEME_OPTIONS.index(scheme_default)}
            code_scheme = st.selectbox(
                "Kiểu mã địa phương", SCHEME_OPTIONS, key=f"scheme_{side}", **scheme_extra,
            )
            unit_default = meta.get("unit") or UNIT_UNKNOWN
            unit_extra = {} if f"unit_{side}" in st.session_state else {"value": unit_default}
            unit_value = st.text_input("Đơn vị khai báo", key=f"unit_{side}", **unit_extra)

            missing = [role for role in CORE_ROLES if not chosen.get(role)]
            if missing:
                st.warning("Còn ô ánh xạ đang trống. Vẫn chạy được; "
                           "hệ thống sẽ báo SCHEMA_COLUMN mức bảng/cột.")

            if st.button(f"Gợi ý ánh xạ bằng AI ({side.upper()})"):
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
                st.caption(f"Nguồn gợi ý: {_source_label(note.get('source'))} • model {note.get('meta', {}).get('model', '—')} "
                           f"• prompt v{note.get('meta', {}).get('prompt_version', '—')} • {note.get('notes', '')}")

            sides[side] = {
                "mapping": chosen, "code_scheme": code_scheme,
                "unit": unit_value.strip() or UNIT_UNKNOWN,
            }

    confirmed = st.checkbox(
        "Tôi đã kiểm tra và xác nhận ánh xạ cột, kiểu mã và đơn vị ở cả hai nguồn."
    )
    if st.button("Chạy kiểm tra chất lượng", type="primary", disabled=not confirmed):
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
        _log("detect", {
            "rules_version": RULES["version"], "alert_count": len(result["alerts"]),
            "by_severity": result["stats"]["alerts_by_severity"],
            "detector_source": result.get("detector_source"),
            "ai_meta": result.get("ai_meta"),
            "mapping_issues": len(issues),
        })
        st.success(f"Đã chạy xong: {len(result['alerts'])} cảnh báo "
                   f"(nguồn: {_source_label(result.get('detector_source'))}).")
        if result.get("detector_source") != "ai":
            st.warning("AI không dùng được nên toàn bộ cảnh báo lần này do bộ quy tắc dự phòng sinh ra: "
                       f"{result.get('ai_meta', {}).get('reason', 'không rõ lý do')}.")


# ---------------------------------------------------------------- màn hình 3
def screen_results() -> None:
    st.header("3. Kết quả")
    result = st.session_state.result
    if not result:
        st.info("Chưa có kết quả. Hãy xác nhận ánh xạ và chạy kiểm tra ở màn hình 2.")
        return
    stats = result["stats"]
    detector = result.get("detector_source") or "rule_fallback"
    ai_meta = result.get("ai_meta") or {}
    if detector == "ai":
        st.info(f"Bộ phát hiện: AI (model {ai_meta.get('model', '—')}, prompt v{ai_meta.get('prompt_version', '—')}; "
                f"{ai_meta.get('chunks', 0)} lô – live {ai_meta.get('live', 0)}, cache {ai_meta.get('cache', 0)}, "
                f"quyết định đã lưu {ai_meta.get('recorded', 0)}). AI tự chọn loại cảnh báo và mức độ.")
    else:
        st.warning(f"Bộ phát hiện: quy tắc dự phòng ({ai_meta.get('reason', 'không rõ lý do')}). "
                   "Toàn bộ cảnh báo trong lần chạy này do quy tắc sinh ra, không trộn với AI.")
    cols = st.columns(5)
    cols[0].metric("Cảnh báo", stats["alert_count"])
    cols[1].metric("BLOCK", stats["alerts_by_severity"]["BLOCK"])
    cols[2].metric("REVIEW", stats["alerts_by_severity"]["REVIEW"])
    cols[3].metric("Ghép được (cả hai)", stats["both"])
    cols[4].metric("Mất khi inner join", stats["inner_loss_total"])
    if stats.get("comparison_blocked"):
        st.warning("So sánh giá trị đang bị chặn: " + ", ".join(stats.get("blocked_indicators") or ["lỗi schema/cột"]))

    alerts = result["alerts"]
    if not alerts:
        st.success("Không phát hiện cảnh báo nào.")
        return

    st.subheader("Bộ lọc")
    fcols = st.columns(4)
    rules = fcols[0].multiselect(
        "Loại lỗi", sorted({a["rule_id"] for a in alerts}), format_func=_rule_label,
    )
    severities = fcols[1].multiselect("Mức độ", SEVERITIES)
    iso = fcols[2].text_input("Địa phương (ISO3)").strip().upper()
    year = fcols[3].number_input("Năm", min_value=0, max_value=2100, value=0, step=1)

    shown = [
        a for a in alerts
        if (not rules or a["rule_id"] in rules)
        and (not severities or a["severity"] in severities)
        and (not iso or str(a["iso3"] or "").upper() == iso)
        and (not year or a["year"] == year)
    ]
    st.caption(f"{len(shown)}/{len(alerts)} cảnh báo khớp bộ lọc.")
    st.dataframe(_alert_frame(shown), hide_index=True, width="stretch")

    if not shown:
        return
    selected_id = st.selectbox("Chọn cảnh báo để xem chi tiết", [a["alert_id"] for a in shown])
    alert = next(a for a in shown if a["alert_id"] == selected_id)

    left, right = st.columns([3, 2])
    with left:
        explanation = explain_alert_rule(alert, RULES)
        st.markdown(f"**{_rule_label(alert['rule_id'])}** • {alert['severity']} • {explanation['where']}")
        st.caption(f"{alert['alert_id']} • mã quy tắc {alert['rule_id']} • quy tắc v{alert['rule_version']} "
                   f"• nguồn quyết định: {_source_label(alert.get('decision_source') or detector)}")

        st.markdown("**Vì sao cảnh báo này?**")
        for reason in explanation["reasons"]:
            st.markdown(f"- {reason}")
        st.markdown(f"**Hướng xử lý:** {explanation['fix']}")

        with st.expander("Bằng chứng và ngưỡng đã dùng"):
            st.write("Mô tả quy tắc:", RULES["descriptions"].get(alert["rule_id"], ""))
            st.write("Ngưỡng trong cấu hình:", RULES["thresholds"])
            st.json(alert["evidence"])

        normalized = st.session_state.normalized or {}
        raw_frames = st.session_state.get("raw") or st.session_state.data or {}
        rows = []
        for ref in alert.get("raw_rows", []):
            side = "a" if ref.get("source_id") == "A" else "b"
            source = raw_frames.get(side)
            if source is None:
                continue
            hit = source[source["source_row"] == ref["source_row"]]
            if not hit.empty:
                rows.append(hit.iloc[0].to_dict())
        if rows:
            st.markdown("**Hàng gốc hai nguồn cạnh nhau**")
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        else:
            st.caption("Cảnh báo mức bảng/cột, không có hàng gốc riêng.")

        st.divider()
        if alert.get("decision_source") == "ai":
            st.caption("Cảnh báo do AI phát hiện từ dữ liệu thô; hệ thống đã kiểm tra rule_id, mức độ và hàng gốc. "
                       "Nút dưới đây viết lại lý do thành đoạn văn dài hơn.")
        else:
            st.caption("Cảnh báo do bộ quy tắc dự phòng sinh từ bằng chứng. "
                       "Nút dưới đây viết lại lý do thành đoạn văn dài hơn.")
        if st.button("Viết lại giải thích bằng AI (tùy chọn)"):
            rule_meta = {
                "description": RULES["descriptions"].get(alert["rule_id"]),
                "thresholds": RULES["thresholds"],
            }
            with st.spinner("Đang hỏi…"):
                explanation_ai = ai.explain_alert(alert, rule_meta)
            _log("ai_explain", {"alert_id": alert["alert_id"], "source": explanation_ai["source"],
                                "model": explanation_ai["meta"].get("model")})
            st.info(explanation_ai["explanation"])
            st.write("Bước tiếp theo:", explanation_ai["next_step"])
            st.caption(f"Nguồn: {explanation_ai['source']} • model {explanation_ai['meta'].get('model','—')} "
                       f"• prompt v{explanation_ai['meta'].get('prompt_version','—')}")

    with right:
        merged = result["merged"]
        st.markdown("**Số liệu đối chiếu**")
        if alert["iso3"] is None:
            st.caption("Cảnh báo áp dụng cho cả chỉ tiêu/cột, không riêng một địa phương hay năm.")
            if alert["rule_id"] == "UNIT_DECLARED_MISMATCH":
                st.write("Đơn vị A:", alert["evidence"].get("units_a"),
                         "• Đơn vị B:", alert["evidence"].get("units_b"))
        else:
            hit = merged[(merged["iso3"] == alert["iso3"]) & (merged["year"] == alert["year"])]
            if hit.empty:
                st.caption("Không có dòng ghép tương ứng (khóa chỉ có ở một nguồn).")
            else:
                row = hit.iloc[0]
                table = {
                    "Nguồn A": [row.get("value_a")], "Nguồn B": [row.get("value_b")],
                    "Đơn vị A": [row.get("unit_a")], "Đơn vị B": [row.get("unit_b")],
                }
                if alert["rule_id"] == "VALUE_DIFF":
                    table["Chênh lệch"] = [alert["evidence"].get("diff")]
                st.table(pd.DataFrame(table))
                st.caption(f"quality_flag: {row.get('quality_flag')} – {_labeled_reasons(row.get('quality_reason'))}")

    st.subheader("Bảng xếp hạng so sánh")
    merged = result["merged"]
    blocked = merged[merged["quality_flag"].isin(["BLOCK", "MISSING"])]
    rankable = merged[~merged["quality_flag"].isin(["BLOCK", "MISSING"])].copy()
    rankable = rankable.sort_values("value_b", ascending=False)
    st.caption(f"Loại khỏi bảng xếp hạng: {len(blocked)} dòng (BLOCK hoặc MISSING).")
    st.dataframe(
        rankable[["iso3", "year", "value_a", "value_b", "quality_flag"]].head(50),
        hide_index=True, width="stretch",
    )
    with st.expander("Lý do các địa phương bị loại"):
        dropped = blocked[["iso3", "year", "presence"]].copy()
        dropped["ly_do"] = [_labeled_reasons(r) for r in blocked["quality_reason"]]
        st.dataframe(dropped.head(200), hide_index=True, width="stretch")


# ---------------------------------------------------------------- màn hình 4
def screen_review() -> None:
    st.header("4. Duyệt")
    result = st.session_state.result
    if not result:
        st.info("Chưa có kết quả để duyệt.")
        return
    alerts = result["alerts"]
    if not alerts:
        st.success("Không có cảnh báo cần duyệt.")
        return

    reviewer = st.text_input("Tên người duyệt *")
    alert_id = st.selectbox("Cảnh báo", [a["alert_id"] for a in alerts])
    decision = st.radio("Quyết định", DECISIONS, horizontal=True)
    reason = st.text_area("Lý do (bắt buộc khi Bỏ qua)")
    if st.button("Ghi quyết định", type="primary"):
        if not reviewer.strip():
            st.error("Bắt buộc nhập tên người duyệt.")
        elif decision == "Bỏ qua" and not reason.strip():
            st.error("Bỏ qua bắt buộc ghi lý do.")
        else:
            alert = next(a for a in alerts if a["alert_id"] == alert_id)
            entry = {
                "alert_id": alert["alert_id"], "rule_id": alert["rule_id"],
                "severity": alert["severity"], "iso3": alert["iso3"], "year": alert["year"],
                "decision": decision, "reason": reason.strip(), "reviewer": reviewer.strip(),
                "decision_source": alert.get("decision_source") or result.get("detector_source"),
                "reviewed_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            }
            st.session_state.reviews.append(entry)
            _log("review", {k: entry[k] for k in ("alert_id", "decision", "reviewer", "decision_source")})
            st.success("Đã ghi quyết định.")

    if st.session_state.reviews:
        st.subheader("Danh sách đã duyệt")
        reviewed = pd.DataFrame(st.session_state.reviews)
        reviewed["loai_loi"] = [_rule_label(r) for r in reviewed["rule_id"]]
        st.dataframe(reviewed.drop(columns=["rule_id"]), hide_index=True, width="stretch")
        review_df = pd.DataFrame(st.session_state.reviews)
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


PAGES = {
    "1. Nạp dữ liệu": screen_load,
    "2. Ánh xạ cột và đơn vị": screen_mapping,
    "3. Kết quả": screen_results,
    "4. Duyệt": screen_review,
    "5. Đánh giá": screen_evaluation,
    "6. Tài liệu": screen_docs,
}

st.sidebar.title("SDG 17 – DQ")
page = st.sidebar.radio("Màn hình", list(PAGES))
st.sidebar.divider()
if ai.available():
    st.sidebar.success(f"AI: {ai.api_config()['model']}")
else:
    st.sidebar.warning("AI: không có key – dùng phương án dự phòng")
st.sidebar.caption(f"Quy tắc v{RULES['version']}")
PAGES[page]()
