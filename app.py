"""Nguyên mẫu kiểm tra chất lượng dữ liệu SDG 17.8.1 khi ghép hai nguồn."""

from __future__ import annotations

import dataclasses
import json
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

from qa import (RULES_VERSION, __version__, ai, audit, benchmark, evaluate,
                ingest, privacy, rag, rules)
from qa.ui import doc_ui, glossary

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"

TYPE_VI = {
    "missing_period": "Thiếu kỳ",
    "unit_mismatch": "Lệch đơn vị",
    "key_mismatch": "Sai khoá",
    "duplicate_key": "Trùng khoá",
    "implausible_value": "Giá trị vô lý",
    "trend_deviation": "Lệch xu hướng",
    "value_mismatch": "Lệch giữa hai nguồn",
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
ss.setdefault("ai", None)

with st.sidebar:
    st.title("🧪 SDG Data QA")
    st.caption("Chỉ tiêu 17.8.1 · dữ liệu tổng hợp cấp tỉnh")
    mode = st.radio("Nguồn dữ liệu", ["Dữ liệu mẫu", "Tải CSV của bạn"])
    reviewer = st.text_input("Người duyệt", placeholder="Họ tên người duyệt")
    st.divider()
    st.caption("Tham số quy tắc")
    fuzzy = st.slider("Ngưỡng khớp tên địa phương", 0.60, 0.99, 0.85, 0.01,
                      help=glossary.help_text("fuzzy"))
    unit_tol = st.slider("Dung sai lệch đơn vị (%)", 5, 50, 15, 1,
                         help=glossary.help_text("unit_tol")) / 100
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
    ss.ai = None

config = {"fuzzy": fuzzy, "unit_tol": unit_tol}
default_a = ingest.guess_mapping(raw_a)
default_b = ingest.guess_mapping(raw_b)
findings = privacy.scan(raw_a) + privacy.scan(raw_b)
blocked = privacy.is_blocked(findings)

st.title("Kiểm tra chất lượng dữ liệu SDG khi ghép nhiều nguồn")
st.caption("Phát hiện thiếu kỳ, lệch đơn vị và sai khoá trên hai bảng chỉ số tổng hợp. "
           "Mọi cảnh báo đều kèm nguồn, quy tắc và hàng gốc để duyệt.")

tab1, tab2, tab3, tab4, tab5 = st.tabs(
    ["1 · Ghép dữ liệu", "2 · Cảnh báo & duyệt", "3 · Đánh giá RAI",
     "4 · Nhật ký & xuất", "5 · Kiến trúc, chức năng & RAI"]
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
            ss.reviews, ss.variants, ss.ai = {}, None, None
        except Exception as exc:  # noqa: BLE001 - hiển thị lỗi cấu hình cho người dùng
            st.error(f"Không chạy được: {exc}")
    if not usable:
        st.caption("Cần chọn tối thiểu cột địa phương, kỳ và giá trị cho cả hai bảng.")

    result = ss.result
    if result:
        st.divider()
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Cảnh báo", len(result.issues),
                  help="Số cảnh báo rules sinh ra cho hai bảng đang dùng")
        m2.metric("Bản ghi ghép được", f"{result.stats['joined_pairs']:,}",
                  help=glossary.help_text("joined_pairs"))
        m3.metric("Tỉnh có ở cả hai nguồn", result.stats["common_provinces"],
                  help="Số địa phương có ít nhất một kỳ ở cả A và B")
        m4.metric("Đơn vị A / B", f"{result.units['unit_a'] or '?'} / "
                                  f"{result.units['unit_b'] or '?'}",
                  help=glossary.help_text("unit_mismatch"))
        if result.notes:
            st.markdown("**Ghi chú độ phủ** (không tính vào precision/recall):")
            st.dataframe(pd.DataFrame(result.notes), hide_index=True)
        with st.expander("Xem nhanh dữ liệu đã nạp"):
            st.markdown("Bảng A")
            st.dataframe(raw_a.head(8), hide_index=True)
            st.markdown("Bảng B")
            st.dataframe(raw_b.head(8), hide_index=True)
        st.caption("Cần giải thích thuật ngữ hoặc cách hoạt động? "
                   "→ tab 5 · Kiến trúc, chức năng & RAI.")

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
            st.dataframe(
                table, hide_index=True, height=260,
                column_config={
                    col: st.column_config.TextColumn(col, help=glossary.header_tip(col))
                    for col in table.columns if glossary.header_tip(col)
                },
            )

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
                review = (ss.ai.reviews.get(issue.id) if ss.ai else None)
                if review:
                    st.markdown("**AI nhận định (advisory, không tự sửa):**",
                                help=glossary.help_text("advisory"))
                    st.caption(f"verdict={review['verdict']} · "
                               f"confidence tự khai={review['confidence']:.2f} "
                               "(chưa hiệu chỉnh)")
                    st.write(review["rationale"] or "—")
                    if review["citation_ids"]:
                        st.caption("Citation: " + ", ".join(review["citation_ids"]))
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

            st.divider()
            with st.expander("🤖 Kiểm định AI (advisory — người duyệt quyết định)"):
                st.caption("AI chỉ nhận định lại ứng viên và giải thích dựa trên hàng gốc + "
                           "knowledge base. AI không sửa kết quả rules và không viết thông "
                           "báo hiển thị; câu chữ vẫn do catalog cố định render.")
                use_kb = st.checkbox("Dùng knowledge base (BM25, không cần embedding)",
                                     value=False, key="ai_kb")
                if st.button("Chạy kiểm định AI", key="run_ai"):
                    with st.spinner("Đang gọi AI…"):
                        kb_by_issue = (rag.retrieve_for_issues(result.issues, k=2)
                                       if use_kb else {})
                        ss.ai = ai.review(result.issues, result.uncertain,
                                          kb_by_issue)
                        ss.ai_kb = kb_by_issue
                review_result = ss.ai
                if review_result:
                    status_vi = {"ok": "thành công", "offline": "offline (giữ rules)",
                                 "invalid": "output không hợp lệ"}
                    st.caption(
                        f"Trạng thái: {status_vi.get(review_result.status, review_result.status)}"
                        f" · model `{review_result.model or '?'}`"
                        f" · {review_result.latency:.1f}s"
                        f" · prompt {review_result.prompt_version}"
                        + (f" · KB {review_result.kb_hash[:8]}"
                           if review_result.kb_hash else " · không KB"))
                    if review_result.errors:
                        st.warning("; ".join(review_result.errors[:3]))
                    review_rows = []
                    for issue in result.issues:
                        review = review_result.reviews.get(issue.id)
                        if not review:
                            continue
                        review_rows.append({
                            "Cảnh báo": f"[{issue.rule}] {TYPE_VI.get(issue.type, issue.type)}"
                                        f" — {issue.geo_name or 'toàn cục'}"
                                        f" {issue.period or ''}".strip(),
                            "Kết luận": review["verdict"],
                            "Đề xuất loại": review["proposed_type"] or "",
                            "Confidence (tự khai)": round(review["confidence"], 2),
                            "Citation": ", ".join(review["citation_ids"]) or "—",
                            "Lý do": review["rationale"],
                        })
                    if review_rows:
                        st.dataframe(pd.DataFrame(review_rows), hide_index=True)
                    else:
                        st.info("AI không đưa ra nhận định cho cảnh báo nào.")
                    if review_result.proposals:
                        st.markdown("**Đề xuất bổ sung (chưa áp dụng)**")
                        st.dataframe(pd.DataFrame([
                            {"Loại": p["type"], "Nguồn": p["source"],
                             "Địa phương": p.get("geo_code") or "—",
                             "Kỳ": p.get("period") or "—",
                             "Confidence (tự khai)": round(p["confidence"], 2),
                             "Lý do": p["rationale"]}
                            for p in review_result.proposals
                        ]), hide_index=True)
                    if use_kb and "ai_kb" in ss and ss.ai_kb:
                        with st.expander("Knowledge base đã truy xuất"):
                            for issue_id, chunks in ss.ai_kb.items():
                                for chunk in chunks:
                                    st.markdown(f"- `{chunk['id']}` (score "
                                                f"{chunk['score']}) — {chunk['title']}"
                                                f" · {chunk['source']} {chunk['pages']}")

    st.caption("`advisory`, `citation`, `message_key` là gì? → tab 5 · Thuật ngữ "
               "hoặc mục Chức năng.")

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
            m1.metric("Precision", f"{sc['precision']:.0%}",
                      help=glossary.help_text("precision"))
            m2.metric("Recall", f"{sc['recall']:.0%}",
                      help=glossary.help_text("recall"))
            m3.metric("F1", f"{sc['f1']:.0%}", help=glossary.help_text("F1"))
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

            st.subheader("Benchmark tiêm lỗi — bằng chứng chính, không phải demo")
            st.caption("Ground truth là mutation đã tiêm (seed cố định), không phải "
                       "nhãn AI. 20 case/loại lỗi + 20 case sạch; 16 nhãn cũ chỉ là "
                       "dev/regression.")
            def _load_results(name):
                path = benchmark.BENCH_DIR / f"results_{name}.json"
                if not path.exists():
                    return None
                data = json.loads(path.read_text(encoding="utf-8"))
                data["_name"] = name
                return data

            test_results = _load_results("test")
            dev_results = _load_results("dev")
            if test_results and len(test_results["arms"]) > 1:
                results = test_results
            else:
                results = dev_results or test_results
            if not results:
                st.info("Chưa có kết quả ablation. Chạy "
                        "`python scripts/run_ablation.py --cases test --arms A`.")
            else:
                st.caption(f"Bộ {results['_name']} · n={results['n']} · "
                           "A=rules, B=AI, C=AI+BM25, D=AI+KB rộng")
                st.dataframe(pd.DataFrame([
                    {"Arm": arm,
                     "Precision": round(v["precision"], 3),
                     "Recall": round(v["recall"], 3),
                     "F1": round(v["f1"], 3),
                     "Case exact": round(v["exact_match"], 3),
                     "Clean FP": round(v["clean_false_positive_rate"], 3),
                     "Localization": round(v["localization_rate"], 3)}
                    for arm, v in results["arms"].items()
                ]), hide_index=True, column_config={
                    col: st.column_config.NumberColumn(col, help=glossary.help_text(key))
                    for col, key in (("Precision", "precision"), ("Recall", "recall"),
                                     ("F1", "F1"), ("Case exact", "exact match"),
                                     ("Clean FP", "clean FP"),
                                     ("Localization", "localization"))
                })
                st.caption("Đọc kèm CI trong benchmark/results_*.json; AI là advisory, "
                           "không tự xoá cảnh báo của rules.")

            st.subheader("Bảo mật, chống chịu — 4 biến thể đầu vào")
            st.caption("Chạy lại toàn bộ quy tắc trên biến thể: đổi tên cột, "
                       "trùng khoá, đổi đơn vị.")
            if st.button("Chạy 4 biến thể"):
                ss.variants = evaluate.robustness(
                    raw_a, ss.active_a, raw_b, ss.active_b,
                    load_provinces(), labels, config)
            if ss.variants:
                st.dataframe(pd.DataFrame(ss.variants), hide_index=True)

    st.caption("Muốn biết `benchmark`, `ablation`, `clean FP`, `localization` nghĩa "
               "là gì và đo thế nào? → tab 5 · RAI và Thuật ngữ.")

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

        ai_meta = dataclasses.asdict(ss.ai) if ss.ai else None
        export = audit.build_export(ss.manifest, result.issues,
                                    list(ss.reviews.values()), ai_meta)
        payload = json.dumps(export, ensure_ascii=False, indent=2).encode("utf-8")
        st.download_button("⬇️ Tải audit JSON", payload,
                           file_name="sdg_audit.json", mime="application/json")
        st.caption("Tệp xuất chỉ gồm trường tổng hợp, hàng gốc đã lọc và nhật ký "
                   "duyệt — không chứa cột cá nhân.")
    st.caption("`manifest`, `SHA-256`, `template_id` là gì? → tab 5 · Thuật ngữ.")

# ---------------------------------------------------------------- Tab 5
with tab5:
    doc_ui.render_tab()
