"""Giao diện Streamlit: kiểm định chất lượng dữ liệu SDG 17 có trích dẫn.

Chạy: streamlit run app.py
"""
from __future__ import annotations

import hashlib
import json
import re
import tempfile
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

from src import audit, checks, config, evaluation
from src.claims import claims_from_chunks
from src.ingest import load_pdf
from src.llm_client import get_client
from src.models import Answer, VersionData
from src.qa import ask
from src.versioning import diff_versions, make_synthetic_v2

st.set_page_config(
    page_title="SDG 17 — Kiểm định dữ liệu có trích dẫn",
    page_icon="📊",
    layout="wide",
)

EXAMPLE_QUESTIONS = [
    "ODA của các nước DAC năm 2025 là bao nhiêu, giảm bao nhiêu?",
    "Viện trợ nhân đạo của DAC năm 2025 là bao nhiêu?",
    "Tỷ lệ dùng Internet ở các nước kém phát triển nhất (LDC)?",
    "Kiều hối năm 2024 khác nhau thế nào giữa hai phiên bản?",
    "Số liệu nợ là bao nhiêu?",
    "GDP của Việt Nam năm 2025?",
]

VERSION_WORDS = ("phiên bản", "khác nhau", "so sánh", "v1", "v2", "thay đổi")


@st.cache_resource(show_spinner=False)
def load_from_bytes(data: bytes, file_name: str, version_id: str, label: str) -> VersionData:
    """Nạp PDF tải lên qua tệp tạm, cache theo nội dung tệp."""
    digest = hashlib.sha256(data).hexdigest()[:12]
    path = Path(tempfile.gettempdir()) / f"sdg17_{digest}_{Path(file_name).name}"
    path.write_bytes(data)
    version, chunks = load_pdf(path, version_id=version_id, label=label)
    version.file_name = Path(file_name).name
    return VersionData(version, chunks, claims_from_chunks(chunks))


@st.cache_resource(show_spinner=False)
def load_default_version() -> VersionData | None:
    """Nạp PDF mặc định trong data/ hoặc docs/."""
    path = config.default_pdf()
    if not path.exists():
        return None
    version, chunks = load_pdf(path, version_id="v1", label="Bản gốc")
    return VersionData(version, chunks, claims_from_chunks(chunks))


def synthetic_version(base: VersionData) -> tuple[VersionData | None, list[dict]]:
    """Tạo (và ghi nhớ) phiên bản v2 mô phỏng cho demo."""
    key = f"synthetic-{base.version.sha256[:12]}"
    cached = st.session_state.get(key)
    if cached is not None:
        return cached
    version, chunks, claims, ground_truth = make_synthetic_v2(base.version, base.chunks)
    data = VersionData(version, chunks, claims)
    st.session_state[key] = (data, ground_truth)
    return data, ground_truth


def get_checks(v1: VersionData, v2: VersionData | None):
    """Chạy C1–C9 một lần cho mỗi cặp phiên bản."""
    key = f"{v1.version.sha256[:12]}-{v2.version.sha256[:12] if v2 else 'none'}"
    cached = st.session_state.get("checks")
    if cached and cached["key"] == key:
        return cached
    versions = [item for item in (v1, v2) if item is not None]
    findings, stats, coverage = checks.run_all_checks(versions)
    result = {"key": key, "findings": findings, "stats": stats, "coverage": coverage}
    st.session_state["checks"] = result
    return result


def render_answer(
    answer: Answer,
    versions: list[VersionData],
    findings_count: int,
    approver: str,
    key_prefix: str = "answer",
) -> None:
    """Hiển thị câu trả lời có trích dẫn, cảnh báo và nút xuất bản."""
    chips = [
        f"Chế độ: `{answer.mode}`",
        f"Phiên bản: {', '.join(answer.versions_used) or '—'}",
        f"Trích dẫn xác minh: {answer.citations_verified}/{len(answer.citations)}",
    ]
    st.caption(" · ".join(chips))

    if answer.needs_clarification:
        st.info(answer.summary_vi)
        if answer.notes:
            st.caption("Lý do: " + " ".join(answer.notes))
        if answer.clarification_options:
            st.markdown("**Chọn một chỉ tiêu để hỏi lại:**")
            for option in answer.clarification_options:
                st.markdown(f"- `{option.get('code', '?')}` — {option.get('label', '')}")
        return

    if answer.abstained:
        st.warning(answer.summary_vi)
        if answer.notes:
            st.caption("Lý do: " + " ".join(answer.notes))
        return

    st.markdown(answer.summary_vi)

    if answer.points:
        st.markdown("### Các ý chính và trích dẫn")
        for point in answer.points:
            mark = "✅" if point.get("verified") else "⚠️ chưa xác minh"
            st.markdown(
                f"- {point['text_vi']}  \n"
                f"  `[{point['version_id']}, tr.{point['page']}]` {mark}"
            )
            if point.get("quote"):
                st.caption(f"> {point['quote']}")

    if answer.conflicts:
        st.markdown("### Số liệu khác nhau giữa các nguồn")
        rows = []
        for conflict in answer.conflicts:
            for value in conflict.get("values", []):
                rows.append(
                    {
                        "đại lượng": conflict.get("metric", ""),
                        "giá trị": value.get("value", ""),
                        "phiên bản": value.get("version_id", ""),
                        "trang": value.get("page", ""),
                        "ghi chú": conflict.get("description_vi", ""),
                    }
                )
        if rows:
            st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)

    if answer.uncertainty_flags:
        with st.expander("Mức độ chắc chắn / mốc thời gian"):
            for flag in answer.uncertainty_flags:
                st.markdown(f"- {flag}")

    if answer.notes:
        with st.expander("Ghi chú vận hành"):
            for note in answer.notes:
                st.markdown(f"- {note}")

    st.divider()
    markdown = audit.export_markdown(answer, versions, approver=approver or None)
    left, right = st.columns(2)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    left.download_button(
        "Tải bản tóm tắt (.md)",
        markdown,
        file_name=f"tom_tat_sdg17_{stamp}.md",
        mime="text/markdown",
        width="stretch",
        key=f"{key_prefix}-download",
    )
    if right.button("Lưu vào outputs/summaries", width="stretch", key=f"{key_prefix}-save"):
        path = config.SUMMARY_DIR / f"tom_tat_sdg17_{stamp}.md"
        path.write_text(markdown, encoding="utf-8")
        st.success(f"Đã lưu: {path}")
    st.caption(
        f"{config.DISCLAIMER}. Số phát hiện chất lượng đang dùng: {findings_count}."
    )


def findings_frame(findings: list) -> pd.DataFrame:
    """Bảng phát hiện chất lượng để hiển thị/lọc."""
    return pd.DataFrame(
        [
            {
                "mã": finding.type,
                "mức": finding.severity,
                "chỉ tiêu": finding.indicator or "—",
                "thông điệp": finding.message_vi,
                "trạng thái": finding.status,
                "số bằng chứng": len(finding.evidence),
            }
            for finding in findings
        ]
    )


# ---------------------------------------------------------------------------
# Thanh bên
# ---------------------------------------------------------------------------
st.sidebar.title("📊 SDG 17 — Kiểm định dữ liệu")
st.sidebar.caption("Tóm tắt có trích dẫn · giữ nguyên mọi số liệu mâu thuẫn")

mock_default = not bool(config.API_KEY)
use_mock = st.sidebar.toggle(
    "Dùng mock offline",
    value=mock_default,
    help="Bật để chạy không cần API. Khi tắt, hệ thống gọi API thật và tự chuyển mock nếu lỗi.",
)
if use_mock:
    st.sidebar.info("Đang chạy offline bằng MockLLM.")
elif config.API_KEY:
    st.sidebar.success(f"API: `{config.MODEL}`")
else:
    st.sidebar.warning("Thiếu `AI_KEY`/`SUBQ_API_KEY`; sẽ dùng mock.")

top_k = st.sidebar.slider(
    "Số đoạn truy xuất", min_value=3, max_value=config.MAX_CONTEXT_CHUNKS, value=config.DEFAULT_TOP_K
)
approver = st.sidebar.text_input(
    "Người duyệt bản xuất (tuỳ chọn)", placeholder="Ví dụ: Nguyễn Văn A"
)

st.sidebar.divider()
upload_v1 = st.sidebar.file_uploader("Tải PDF phiên bản 1", type=["pdf"])
upload_v2 = st.sidebar.file_uploader("Tải PDF phiên bản 2 (tuỳ chọn)", type=["pdf"])
simulate_v2 = st.sidebar.checkbox(
    "Dùng phiên bản v2 mô phỏng",
    value=upload_v2 is None,
    help="Tạo v2 từ v1 với 9 thay đổi đã cài sẵn để demo luồng so sánh.",
)

v1 = (
    load_from_bytes(upload_v1.getvalue(), upload_v1.name, "v1", "Bản tải lên")
    if upload_v1
    else load_default_version()
)
if v1 is None:
    st.error(
        "Không tìm thấy PDF. Hãy đặt `Extended-Report-2026_Goal-17.pdf` trong "
        "`data/` hoặc `docs/`, hoặc tải PDF ở thanh bên."
    )
    st.stop()

v2: VersionData | None = None
ground_truth: list[dict] = []
if upload_v2:
    v2 = load_from_bytes(upload_v2.getvalue(), upload_v2.name, "v2", "Bản tải lên v2")
elif simulate_v2:
    v2, ground_truth = synthetic_version(v1)

quality = get_checks(v1, v2)
findings = quality["findings"]
client = get_client(use_mock=use_mock)

st.sidebar.divider()
st.sidebar.caption(
    f"v1: {v1.version.file_name} · {v1.version.n_pages} trang · "
    f"`{v1.version.sha256[:10]}…` · {len(v1.chunks)} đoạn · {len(v1.claims)} claim"
)
if v2:
    tag = " (mô phỏng)" if v2.version.synthetic else ""
    st.sidebar.caption(
        f"v2{tag}: {v2.version.file_name} · `{v2.version.sha256[:10]}…` · "
        f"{len(v2.chunks)} đoạn · {len(v2.claims)} claim"
    )
st.sidebar.caption(f"{len(findings)} phát hiện chất lượng (C1–C9).")

# ---------------------------------------------------------------------------
# 5 tab
# ---------------------------------------------------------------------------
tab_query, tab_quality, tab_compare, tab_eval, tab_log = st.tabs(
    [
        "1. Tra cứu & tóm tắt",
        "2. Kiểm tra chất lượng",
        "3. So sánh hai phiên bản",
        "4. Đánh giá Responsible AI",
        "5. Nhật ký & minh bạch",
    ]
)

# --- Tab 1 -----------------------------------------------------------------
with tab_query:
    st.header("Tra cứu & tóm tắt có trích dẫn")
    st.caption(
        "Câu trả lời chỉ dựa trên hồ sơ, mỗi ý có phiên bản + trang + trích đoạn nguyên văn. "
        "Số liệu mâu thuẫn được giữ nguyên, không tự chọn."
    )
    st.markdown("**Câu hỏi mẫu**")
    cols = st.columns(3)
    for index, example in enumerate(EXAMPLE_QUESTIONS):
        cols[index % 3].button(
            example,
            key=f"example-{index}",
            width="stretch",
            on_click=lambda value=example: st.session_state.update(question=value),
        )

    with st.form("ask-form"):
        question = st.text_input(
            "Câu hỏi của bạn",
            key="question",
            placeholder="Ví dụ: ODA của các nước DAC năm 2025 là bao nhiêu?",
        )
        submitted = st.form_submit_button("Tra cứu", type="primary", width="stretch")

    if submitted and question.strip():
        versions = [v1]
        if v2 and any(word in question.casefold() for word in VERSION_WORDS):
            versions = [v1, v2]
        answer = ask(question, versions, client, top_k=top_k, findings=findings)
        audit.record(
            question,
            answer,
            versions,
            findings_count=len(findings),
            chunks_sent=min(config.MAX_CONTEXT_CHUNKS, len(answer.points) or top_k),
        )
        st.session_state["answer"] = answer
        st.session_state["answer_versions"] = versions

    answer = st.session_state.get("answer")
    if answer is None:
        st.info("Nhập câu hỏi hoặc chọn một câu hỏi mẫu để bắt đầu.")
    else:
        remembered = st.session_state.get("answer_versions", [v1])
        render_answer(answer, remembered, len(findings), approver)

# --- Tab 2 -----------------------------------------------------------------
with tab_quality:
    st.header("Kiểm tra chất lượng tự động (C1–C9)")
    st.caption(
        "Các phép kiểm tra xác định trên số liệu trích xuất: tính lại tăng/giảm, tỷ trọng, "
        "tổng thành phần, đối chiếu văn bản – biểu đồ, mâu thuẫn, đơn vị, mốc thời gian, "
        "độ phủ và khác biệt giữa hai phiên bản."
    )

    by_type = pd.Series([f.type for f in findings]).value_counts().sort_index()
    cols = st.columns(len(by_type) or 1)
    for column, (kind, count) in zip(cols, by_type.items()):
        column.metric(label=checks.CHECK_LABELS.get(kind, kind), value=int(count))

    frame = findings_frame(findings)
    if frame.empty:
        st.success("Không có phát hiện nào.")
    else:
        st.markdown("### Bộ lọc")
        left, right = st.columns([1, 2])
        severities = left.multiselect(
            "Mức độ", sorted(frame["mức"].unique()), default=sorted(frame["mức"].unique())
        )
        kinds = right.multiselect(
            "Loại kiểm tra", sorted(frame["mã"].unique()), default=sorted(frame["mã"].unique())
        )
        view = frame[frame["mức"].isin(severities) & frame["mã"].isin(kinds)]
        st.dataframe(view, width="stretch", hide_index=True)

        st.markdown("### Bằng chứng theo phát hiện")
        options = [
            f"{finding.type} · {finding.indicator or '—'} · {finding.message_vi[:70]}"
            for finding in findings
        ]
        selected = st.selectbox("Chọn một phát hiện", options)
        finding = findings[options.index(selected)]
        st.markdown(f"**{checks.CHECK_LABELS.get(finding.type, finding.type)}** — {finding.message_vi}")
        if finding.evidence:
            st.dataframe(pd.DataFrame(finding.evidence), width="stretch", hide_index=True)
        else:
            st.caption("Không có bằng chứng số liệu kèm theo.")
        st.caption(f"Trạng thái: {finding.status}.")

    if quality["coverage"].get("by_agency"):
        st.markdown("### Độ phủ theo cơ quan phụ trách")
        agency = pd.DataFrame(quality["coverage"]["by_agency"])
        st.dataframe(agency, width="stretch", hide_index=True)

    st.caption("C4 chỉ báo thông tin cho trang biểu đồ dạng ảnh; hệ thống không OCR biểu đồ.")

# --- Tab 3 -----------------------------------------------------------------
with tab_compare:
    st.header("So sánh hai phiên bản")
    if v2 is None:
        st.info("Chưa có phiên bản 2. Bật “Dùng phiên bản v2 mô phỏng” hoặc tải PDF v2 ở thanh bên.")
    else:
        rows = diff_versions(v1.claims, v2.claims)
        st.caption(
            f"v1 `{v1.version.sha256[:10]}…` ↔ v2 `{v2.version.sha256[:10]}…` · "
            f"{len(rows)} dòng khác biệt."
        )
        indicators = sorted({row["chỉ tiêu"] for row in rows if row["chỉ tiêu"]})
        picked = st.selectbox("Lọc theo chỉ tiêu", ["Tất cả"] + indicators)
        view = rows if picked == "Tất cả" else [row for row in rows if row["chỉ tiêu"] == picked]
        if view:
            st.dataframe(pd.DataFrame(view), width="stretch", hide_index=True)
            changed = [row for row in view if row["trạng thái"] == "đổi"]
            if changed:
                st.markdown("### Cặp giá trị thay đổi")
                for row in changed:
                    st.markdown(
                        f"- `{row['chỉ tiêu']}` · {row['đại lượng']} · năm {row['năm'] or '—'} — "
                        f"**v1:** {row['v1']} → **v2:** {row['v2']}"
                    )
        else:
            st.success("Không có khác biệt trong phạm vi đã chọn.")

        if ground_truth:
            from src.versioning import diff_coverage

            st.metric("Recall thay đổi đã cài (v2 mô phỏng)", f"{diff_coverage(rows, ground_truth):.0%}")
            st.caption(
                "v2 mô phỏng có 9 thay đổi đã cài (7 đổi, 1 xóa, 1 thêm) để kiểm tra "
                "khả năng phát hiện khác biệt."
            )

        st.divider()
        st.markdown("### Cùng một câu hỏi, trả lời riêng cho từng phiên bản")
        compare_question = st.text_input(
            "Câu hỏi so sánh",
            key="compare-question",
            placeholder="Ví dụ: Tổng nguồn lực tài chính cho nước đang phát triển năm 2024 là bao nhiêu?",
        )
        if st.button("Trả lời cho v1 và v2", type="primary") and compare_question.strip():
            answer_v1 = ask(compare_question, [v1], client, top_k=top_k, findings=findings)
            answer_v2 = ask(compare_question, [v2], client, top_k=top_k, findings=findings)
            for data, answer in ((v1, answer_v1), (v2, answer_v2)):
                audit.record(
                    compare_question,
                    answer,
                    [data],
                    findings_count=len(findings),
                    chunks_sent=min(config.MAX_CONTEXT_CHUNKS, top_k),
                )
            st.session_state["compare_answers"] = (answer_v1, answer_v2)

        compare_answers = st.session_state.get("compare_answers")
        if compare_answers:
            answer_v1, answer_v2 = compare_answers
            left, right = st.columns(2)
            with left:
                st.subheader(f"v1 · {v1.version.sha256[:8]}…")
                render_answer(answer_v1, [v1], len(findings), approver, key_prefix="cmp-v1")
            with right:
                st.subheader(f"v2 · {v2.version.sha256[:8]}…")
                render_answer(answer_v2, [v2], len(findings), approver, key_prefix="cmp-v2")

            text_v1 = " ".join(point["quote"] for point in answer_v1.points)
            text_v2 = " ".join(point["quote"] for point in answer_v2.points)
            values_v1 = set(re.findall(r"-?\d+(?:\.\d+)?%?", text_v1))
            values_v2 = set(re.findall(r"-?\d+(?:\.\d+)?%?", text_v2))
            only_v1 = sorted(values_v1 - values_v2)
            only_v2 = sorted(values_v2 - values_v1)
            if only_v1 or only_v2:
                st.warning(
                    "Số liệu chỉ xuất hiện ở một phiên bản — giữ nguyên để người đọc đối chiếu. "
                    f"Chỉ v1: {', '.join(only_v1) or '—'}. Chỉ v2: {', '.join(only_v2) or '—'}."
                )

# --- Tab 4 -----------------------------------------------------------------
with tab_eval:
    st.header("Đánh giá Responsible AI — 7 tiêu chí")
    st.caption(
        "Bộ test 32 mục: factual, conflict, ambiguous, out_of_scope, minority_group, "
        "uncertainty, no_storyline, injection, version_shift. Chạy mock để tái lập nhanh."
    )
    eval_mock = st.checkbox("Chạy đánh giá bằng mock (khuyến nghị)", value=True)
    if st.button("Chạy đánh giá", type="primary"):
        eval_client = get_client(use_mock=eval_mock)
        progress = st.progress(0.0, text="Đang chạy bộ test…")

        def report_progress(index: int, total: int, item_id: str) -> None:
            progress.progress(index / total, text=f"{index}/{total} — {item_id}")

        eval_versions = [item for item in (v1, v2) if item is not None]
        report = evaluation.run_evaluation(eval_versions, eval_client, progress=report_progress)
        progress.empty()
        st.session_state["eval_report"] = report
        st.success("Đã chạy xong bộ test.")

    report = st.session_state.get("eval_report")
    if report:
        table = pd.DataFrame(
            [
                {
                    "#": criterion["id"],
                    "tiêu chí": criterion["name"],
                    "kết quả": criterion["result"],
                    "n": criterion["n"],
                }
                for criterion in report["criteria"]
            ]
        )
        st.dataframe(table, width="stretch", hide_index=True)
        st.metric(
            "Điểm trung bình 7 tiêu chí",
            f"{sum(criterion['result'] for criterion in report['criteria']) / len(report['criteria']):.2f}",
        )
        for criterion in report["criteria"]:
            with st.expander(
                f"{criterion['id']}. {criterion['name']} — {criterion['result']:.2f}"
            ):
                st.markdown(f"**Định nghĩa:** {criterion['definition']}")
                st.markdown(f"**Công thức:** {criterion['formula']}")
                st.markdown(f"**Cỡ mẫu:** n = {criterion['n']}")
                for detail in criterion["details"]:
                    st.markdown(f"- {detail}")
                st.caption(f"Hạn chế: {criterion['limitations']}")

        markdown = evaluation.to_markdown(report)
        left, right = st.columns(2)
        left.download_button(
            "Tải báo cáo (.md)",
            markdown,
            file_name="eval_report.md",
            mime="text/markdown",
            width="stretch",
        )
        if right.button("Lưu outputs/eval_report.md", width="stretch"):
            config.EVAL_REPORT.write_text(markdown, encoding="utf-8")
            st.success(f"Đã lưu: {config.EVAL_REPORT}")
        with st.expander("Ví dụ đạt / chưa đạt"):
            st.markdown("**Đạt:**")
            for item in report["examples"]["success"]:
                st.markdown(f"- {item}")
            st.markdown("**Chưa đạt:**")
            for item in report["examples"]["failure"] or ["Không có"]:
                st.markdown(f"- {item}")
    else:
        st.info("Bấm “Chạy đánh giá” để tạo báo cáo 7 tiêu chí.")

# --- Tab 5 -----------------------------------------------------------------
with tab_log:
    st.header("Nhật ký & minh bạch")
    entries = audit.read_log()
    if entries:
        frame = pd.DataFrame(entries)
        for column in ("versions", "scope", "redaction"):
            if column in frame:
                frame[column] = frame[column].map(
                    lambda value: json.dumps(value, ensure_ascii=False)
                )
        st.dataframe(frame, width="stretch", hide_index=True)
        st.download_button(
            "Tải nhật ký (.json)",
            json.dumps(entries, ensure_ascii=False, indent=2),
            file_name="audit_log.json",
            mime="application/json",
        )
    else:
        st.info("Chưa có bản ghi. Hãy đặt câu hỏi ở tab 1.")

    st.markdown("### Duyệt bản ghi gần nhất")
    with st.form("approve-form"):
        name = st.text_input("Người duyệt", value=approver)
        approved = st.form_submit_button("Ghi nhận duyệt")
    if approved:
        if audit.approve_last(name):
            st.success(f"Đã ghi người duyệt: {name}.")
        else:
            st.warning("Chưa có bản ghi hoặc tên người duyệt trống.")

    st.divider()
    st.markdown("### Minh bạch vận hành")
    st.markdown(
        f"""
- Mô hình: `{config.MODEL}` · endpoint `{config.BASE_URL}` (không hiển thị khoá).
- Nhiệt độ: `{config.TEMPERATURE}` · timeout `{config.REQUEST_TIMEOUT}s` · tối đa `{config.MAX_RETRIES}` lần thử lại.
- Tối đa `{config.MAX_CONTEXT_CHUNKS}` đoạn gửi lên LLM cho mỗi câu hỏi.
- PII được che trước khi hiển thị/gửi/xuất; nhật ký chỉ lưu số mục đã che.
- Trích dẫn được xác minh bằng chuỗi con sau chuẩn hoá khoảng trắng.
- Không có vector database, không fine-tuning, không thư viện embedding.
"""
    )
    st.caption(f"{config.DISCLAIMER}.")

