"""Nguyên mẫu kiểm tra chất lượng dữ liệu SDG 17.8.1 khi ghép hai nguồn."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

from qa import RULES_VERSION, __version__, audit, evaluate, ingest, privacy, rules

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"

TYPE_VI = {
    "missing_period": "Thiếu kỳ",
    "unit_mismatch": "Lệch đơn vị",
    "key_mismatch": "Sai khoá",
    "duplicate_key": "Trùng khoá",
    "implausible_value": "Giá trị vô lý",
}
SEV_VI = {"high": "Cao", "medium": "Trung bình", "low": "Thấp"}

st.set_page_config(page_title="SDG 17.8.1 — Kiểm tra ghép dữ liệu",
                   page_icon="🧪", layout="wide")


@st.cache_data
def load_provinces() -> pd.DataFrame:
    return pd.read_csv(DATA / "provinces.csv", dtype=str, keep_default_na=False)


@st.cache_data
def sample_payload():
    a = (DATA / "source_a.csv").read_bytes()
    b = (DATA / "source_b.csv").read_bytes()
    labels = json.loads((DATA / "labels.json").read_text(encoding="utf-8"))
    return a, b, labels


def mapping_widgets(label, raw, default, sig, side):
    options = ["(không dùng)"] + list(raw.columns)
    out = {}
    specs = [("geo", "cột địa phương"), ("period", "cột kỳ"),
             ("value", "cột giá trị"), ("unit", "cột đơn vị")]
    for col, (key, caption) in zip(st.columns(4), specs):
        preferred = default.get(key)
        index = options.index(preferred) if preferred in options else 0
        choice = col.selectbox(f"{label} · {caption}", options, index=index,
                               key=f"{side}_{key}_{sig}")
        out[key] = None if choice == "(không dùng)" else choice
    return out


ss = st.session_state
ss.setdefault("result", None)
ss.setdefault("reviews", {})
ss.setdefault("variants", None)
ss.setdefault("privacy_demo", None)
ss.setdefault("sig", None)
ss.setdefault("labels", None)

with st.sidebar:
    st.title("🧪 SDG Data QA")
    st.caption("Chỉ tiêu 17.8.1 · dữ liệu tổng hợp cấp tỉnh")
    mode = st.radio("Nguồn dữ liệu", ["Dữ liệu mẫu", "Tải CSV của bạn"])
    reviewer = st.text_input("Người duyệt", placeholder="Họ tên người duyệt")
    st.divider()
    st.caption("Tham số quy tắc")
    fuzzy = st.slider("Ngưỡng khớp tên địa phương", 0.60, 0.99, 0.85, 0.01)
    unit_tol = st.slider("Dung sai lệch đơn vị (%)", 5, 50, 15, 1) / 100
    st.divider()
    st.caption(f"Phiên bản {__version__} · quy tắc {RULES_VERSION}")

a_bytes = b_bytes = None
names: tuple[str, str]
labels = None
if mode == "Dữ liệu mẫu":
    a_bytes, b_bytes, labels = sample_payload()
    names = ("source_a.csv", "source_b.csv")
else:
    up_a = st.sidebar.file_uploader("Bảng A — CSV", type=["csv"], key="up_a")
    up_b = st.sidebar.file_uploader("Bảng B — CSV", type=["csv"], key="up_b")
    if up_a and up_b:
        a_bytes, b_bytes = up_a.getvalue(), up_b.getvalue()
        names = (up_a.name, up_b.name)
    else:
        st.info("Chưa đủ hai tệp — đang dùng dữ liệu mẫu để bạn thử giao diện.")
        a_bytes, b_bytes, labels = sample_payload()
        names = ("source_a.csv", "source_b.csv")

raw_a = ingest.read_csv_bytes(a_bytes)
raw_b = ingest.read_csv_bytes(b_bytes)

sig = ingest.sha256_bytes(a_bytes + b_bytes)[:12] + ("L" if labels else "U")
if ss.sig != sig:
    ss.sig = sig
    ss.result = None
    ss.reviews = {}
    ss.variants = None
    ss.privacy_demo = None
    ss.labels = labels

config = {"fuzzy": fuzzy, "unit_tol": unit_tol}
default_a = ingest.guess_mapping(raw_a)
default_b = ingest.guess_mapping(raw_b)
findings = privacy.scan(raw_a) + privacy.scan(raw_b)
blocked = privacy.is_blocked(findings)

st.title("Kiểm tra chất lượng dữ liệu SDG khi ghép nhiều nguồn")
st.caption("Phát hiện thiếu kỳ, lệch đơn vị và sai khoá trên hai bảng chỉ số tổng hợp. "
           "Mọi cảnh báo đều kèm nguồn, quy tắc và hàng gốc để duyệt.")

tab1, tab2, tab3, tab4 = st.tabs(
    ["1 · Ghép dữ liệu", "2 · Cảnh báo & duyệt", "3 · Đánh giá RAI", "4 · Nhật ký & xuất"]
)

# ---------------------------------------------------------------- Tab 1
with tab1:
    st.subheader("Ghép hai bảng theo (địa phương, kỳ)")
    st.caption("Đổi tên cột không sao — hệ thống tự đoán theo từ đồng nghĩa, "
               "bạn vẫn sửa tay được bên dưới.")
    col_a, col_b = st.columns(2)
    with col_a:
        st.markdown(f"**Nguồn A** · `{names[0]}` · {len(raw_a)} dòng")
        map_a = mapping_widgets("A", raw_a, default_a, sig, "A")
        if map_a["unit"]:
            st.caption("Đơn vị: " + ", ".join(
                sorted(set(raw_a[map_a["unit"]].astype(str)))))
    with col_b:
        st.markdown(f"**Nguồn B** · `{names[1]}` · {len(raw_b)} dòng")
        map_b = mapping_widgets("B", raw_b, default_b, sig, "B")
        if map_b["unit"]:
            st.caption("Đơn vị: " + ", ".join(
                sorted(set(raw_b[map_b["unit"]].astype(str)))))

    st.divider()
    if blocked:
        st.error("⛔ Chặn ghép: phát hiện dữ liệu cá nhân.")
        for finding in findings:
            st.write(f"- {finding['message']}")
    else:
        st.success("✅ Không phát hiện cột/giá trị cá nhân. Hai bảng chỉ chứa "
                   "số liệu tổng hợp theo tỉnh và kỳ.")

    usable = all(map_a.get(k) for k in ("geo", "period", "value")) and \
        all(map_b.get(k) for k in ("geo", "period", "value"))
    if st.button("Chạy kiểm tra chất lượng", type="primary",
                 disabled=blocked or not usable):
        try:
            result = rules.detect(raw_a, map_a, raw_b, map_b, load_provinces(), config)
            manifest = audit.build_manifest(
                [
                    {"source": "A", "name": names[0],
                     "sha256": ingest.sha256_bytes(a_bytes), "bytes": len(a_bytes),
                     "rows": len(raw_a)},
                    {"source": "B", "name": names[1],
                     "sha256": ingest.sha256_bytes(b_bytes), "bytes": len(b_bytes),
                     "rows": len(raw_b)},
                ],
                map_a, map_b, result.units, config,
            )
            ss.result, ss.manifest = result, manifest
            ss.active_a, ss.active_b = map_a, map_b
            ss.labels = labels
            ss.reviews, ss.variants = {}, None
        except Exception as exc:  # noqa: BLE001 - hiển thị lỗi cấu hình cho người dùng
            st.error(f"Không chạy được: {exc}")
    if not usable:
        st.caption("Cần chọn tối thiểu cột địa phương, kỳ và giá trị cho cả hai bảng.")

    result = ss.result
    if result:
        st.divider()
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Cảnh báo", len(result.issues))
        m2.metric("Bản ghi ghép được", f"{result.stats['joined_pairs']:,}")
        m3.metric("Tỉnh có ở cả hai nguồn", result.stats["common_provinces"])
        m4.metric("Đơn vị A / B", f"{result.units['unit_a'] or '?'} / "
                                  f"{result.units['unit_b'] or '?'}")
        if result.notes:
            st.markdown("**Ghi chú độ phủ** (không tính vào precision/recall):")
            st.dataframe(pd.DataFrame(result.notes), hide_index=True)
        with st.expander("Xem nhanh dữ liệu đã nạp"):
            st.markdown("Bảng A")
            st.dataframe(raw_a.head(8), hide_index=True)
            st.markdown("Bảng B")
            st.dataframe(raw_b.head(8), hide_index=True)

# ---------------------------------------------------------------- Tab 2
with tab2:
    result = ss.result
    if not result:
        st.info("Chạy kiểm tra ở tab 1 để xem danh sách cần duyệt.")
    else:
        st.subheader("Danh sách cảnh báo cần duyệt")
        reviewed = len(ss.reviews)
        c1, c2, c3 = st.columns(3)
        c1.metric("Tổng cảnh báo", len(result.issues))
        c2.metric("Đã duyệt", reviewed)
        c3.metric("Còn lại", len(result.issues) - reviewed)

        types = sorted({i.type for i in result.issues})
        chosen = st.multiselect("Lọc loại lỗi", types, default=types,
                                format_func=lambda t: TYPE_VI.get(t, t))
        filtered = [i for i in result.issues if i.type in chosen]
        if not filtered:
            st.warning("Không có cảnh báo khớp bộ lọc.")
        else:
            table = pd.DataFrame([
                {"Mức độ": SEV_VI[i.severity], "Loại": TYPE_VI.get(i.type, i.type),
                 "Nguồn": i.source, "Địa phương": i.geo_name or "—",
                 "Kỳ": str(i.period) if i.period is not None else "—",
                 "Quy tắc": i.rule, "Giải thích": i.explanation}
                for i in filtered
            ])
            st.dataframe(table, hide_index=True, height=260)

            by_id = {i.id: i for i in filtered}

            def issue_label(issue_id):
                issue = by_id[issue_id]
                where = issue.geo_name or "toàn cục"
                when = f" · {issue.period}" if issue.period is not None else ""
                return f"[{issue.rule}] {TYPE_VI.get(issue.type, issue.type)} — {where}{when}"

            selected = st.selectbox("Chọn cảnh báo để xem hàng gốc",
                                    list(by_id), format_func=issue_label)
            issue = by_id[selected]
            left, right = st.columns([3, 2])
            with left:
                st.markdown(f"**{TYPE_VI.get(issue.type, issue.type)}** · "
                            f"mức {SEV_VI[issue.severity]} · nguồn `{issue.source}`")
                st.write(issue.explanation)
                st.markdown(f"**Gợi ý xử lý:** {issue.suggestion}")
                if issue.detail:
                    st.caption("Chi tiết: " + json.dumps(issue.detail, ensure_ascii=False))
                status = ss.reviews.get(issue.id)
                if status:
                    st.info(f"Đã {status['decision']} bởi {status['reviewer']} "
                            f"lúc {status['at']}"
                            + (f" — ghi chú: {status['note']}" if status.get("note") else ""))
            with right:
                st.markdown("**Hàng gốc**")
                st.dataframe(pd.DataFrame(issue.rows), hide_index=True)

            st.divider()
            note = st.text_area("Ghi chú duyệt (tuỳ chọn)", key=f"note_{issue.id}")
            b1, b2, _ = st.columns([1, 1, 3])
            if b1.button("✅ Chấp nhận (lỗi thật)", key=f"ok_{issue.id}"):
                if not reviewer.strip():
                    st.warning("Nhập tên người duyệt ở sidebar trước khi duyệt.")
                else:
                    ss.reviews[issue.id] = {
                        "issue_id": issue.id, "decision": "chấp nhận",
                        "reviewer": reviewer.strip(), "note": note,
                        "at": datetime.now().isoformat(timespec="seconds"),
                    }
                    st.rerun()
            if b2.button("❌ Từ chối (báo nhầm)", key=f"no_{issue.id}"):
                if not reviewer.strip():
                    st.warning("Nhập tên người duyệt ở sidebar trước khi duyệt.")
                else:
                    ss.reviews[issue.id] = {
                        "issue_id": issue.id, "decision": "từ chối",
                        "reviewer": reviewer.strip(), "note": note,
                        "at": datetime.now().isoformat(timespec="seconds"),
                    }
                    st.rerun()

# ---------------------------------------------------------------- Tab 3
with tab3:
    result = ss.result
    if not result:
        st.info("Chạy kiểm tra ở tab 1 trước.")
    else:
        st.subheader("Riêng tư — kiểm tra trước khi ghép")
        if not findings:
            st.success("Không có cột/giá trị cá nhân trong hai bảng đang dùng.")
        else:
            for finding in findings:
                (st.error if finding["level"] == "block" else st.warning)(
                    finding["message"])
        if st.button("Thử chèn cột email vào bảng A"):
            demo = raw_a.copy()
            demo["email"] = [f"user{i}@example.com" for i in range(len(demo))]
            ss.privacy_demo = privacy.scan(demo)
        if ss.privacy_demo:
            st.error("Kết quả khi chèn cột email: "
                     + " | ".join(f["message"] for f in ss.privacy_demo))

        labels = ss.labels
        if not labels:
            st.info("Dữ liệu tải lên không kèm labels.json nên không đo được "
                    "precision/recall. Dùng dữ liệu mẫu để xem phần đánh giá đầy đủ.")
        else:
            sc = evaluate.score(result.issues, labels)
            st.subheader("Hợp lệ, tin cậy — precision / recall trên lỗi có đáp án")
            m1, m2, m3 = st.columns(3)
            m1.metric("Precision", f"{sc['precision']:.0%}")
            m2.metric("Recall", f"{sc['recall']:.0%}")
            m3.metric("F1", f"{sc['f1']:.0%}")
            st.caption(f"Đúng {sc['tp']} · báo nhầm {sc['fp']} · bỏ sót {sc['fn']} "
                       f"trên {len(labels)} nhãn.")
            st.dataframe(pd.DataFrame(sc["by_type"]), hide_index=True)
            if sc["fp_keys"] or sc["fn_keys"]:
                with st.expander("Chi tiết báo nhầm / bỏ sót"):
                    st.write("Báo nhầm:", sc["fp_keys"])
                    st.write("Bỏ sót:", sc["fn_keys"])

            st.subheader("Công bằng — lỗi theo địa phương nhiều / ít dữ liệu")
            fair = evaluate.fairness(result.issues, labels,
                                     result.stats["geo_b_periods"],
                                     result.stats["geo_names"])
            if fair:
                st.dataframe(pd.DataFrame(fair), hide_index=True)
                st.bar_chart(pd.DataFrame(fair), x="Nhóm", y="Recall")

            st.subheader("An toàn — địa phương thiếu số liệu được gắn cờ")
            saf = evaluate.safety(result)
            st.metric("Tỷ lệ được gắn cờ trước khi so sánh", f"{saf['rate']:.0%}")
            st.dataframe(pd.DataFrame(saf["table"]), hide_index=True)
            if result.notes:
                st.caption("Các địa phương cần lưu ý: "
                           + ", ".join(n["geo_name"] for n in result.notes))

            st.subheader("Bảo mật, chống chịu — 4 biến thể đầu vào")
            st.caption("Chạy lại toàn bộ quy tắc trên biến thể: đổi tên cột, "
                       "trùng khoá, đổi đơn vị.")
            if st.button("Chạy 4 biến thể"):
                ss.variants = evaluate.robustness(
                    raw_a, ss.active_a, raw_b, ss.active_b,
                    load_provinces(), labels, config)
            if ss.variants:
                st.dataframe(pd.DataFrame(ss.variants), hide_index=True)

# ---------------------------------------------------------------- Tab 4
with tab4:
    result = ss.result
    if not result:
        st.info("Chạy kiểm tra ở tab 1 để tạo manifest phiên bản nguồn.")
    else:
        st.subheader("Manifest nguồn và quy tắc ghép")
        files = pd.DataFrame(ss.manifest["files"])
        files["sha256"] = files["sha256"].str[:16] + "…"
        st.dataframe(files, hide_index=True)
        st.caption(f"Quy tắc {ss.manifest['rules_version']} · tạo lúc "
                   f"{ss.manifest['created_at']}")
        with st.expander("Xem toàn bộ manifest và cấu hình"):
            st.json(ss.manifest)

        st.subheader("Nhật ký người duyệt")
        if ss.reviews:
            st.dataframe(pd.DataFrame(list(ss.reviews.values())), hide_index=True)
        else:
            st.caption("Chưa có cảnh báo nào được duyệt.")

        export = audit.build_export(ss.manifest, result.issues,
                                    list(ss.reviews.values()))
        payload = json.dumps(export, ensure_ascii=False, indent=2).encode("utf-8")
        st.download_button("⬇️ Tải audit JSON", payload,
                           file_name="sdg_audit.json", mime="application/json")
        st.caption("Tệp xuất chỉ gồm trường tổng hợp, hàng gốc đã lọc và nhật ký "
                   "duyệt — không chứa cột cá nhân.")
