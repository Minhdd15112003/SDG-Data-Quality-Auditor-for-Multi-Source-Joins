"""Thành phần giao diện dùng chung cho ứng dụng Streamlit."""

from __future__ import annotations

from html import escape

import streamlit as st

from src.normalize import UNIT_UNKNOWN

ROLE_LABELS = {
    "entity_code": "Mã địa phương",
    "entity_name": "Tên địa phương",
    "year": "Năm",
    "value": "Giá trị",
    "indicator": "Cột chỉ tiêu (nếu có)",
    "dimensions": "Cột chiều phân tổ (nếu có)",
    "unit": "Cột đơn vị (nếu có)",
}

SCHEME_LABELS = {
    "auto": "Tự nhận diện",
    "m49": "Mã M49 (UN)",
    "iso3": "Mã ISO3 (3 chữ)",
    "iso2": "Mã ISO2 (2 chữ)",
}

SEVERITY_LABELS = {
    "BLOCK": "BLOCK · Chặn so sánh",
    "REVIEW": "REVIEW · Cần duyệt",
    "INFO": "INFO · Thông tin",
}
SEVERITY_ORDER = {"BLOCK": 0, "REVIEW": 1, "INFO": 2}

CATEGORY_LABELS = {
    "all": "Tất cả",
    "period": "Thiếu kỳ",
    "unit": "Đơn vị & giá trị",
    "key": "Sai khóa",
    "schema": "Cấu trúc bảng",
}
CATEGORY_KEYS = ["all", "period", "unit", "key", "schema"]

STEP_LABELS = [
    "Nạp dữ liệu",
    "Ánh xạ & đơn vị",
    "Kết quả",
    "Duyệt",
]

THEME_CSS = """<style>
@import url('https://fonts.googleapis.com/css2?family=Fira+Code:wght@400;500;600&family=Fira+Sans:wght@400;500;600;700&display=swap');
:root {
  --sdg-primary: #1E40AF;
  --sdg-secondary: #3B82F6;
  --sdg-accent: #D97706;
  --sdg-bg: #F8FAFC;
  --sdg-card: #FFFFFF;
  --sdg-text: #0F172A;
  --sdg-muted: #475569;
  --sdg-border: #DBEAFE;
  --sdg-danger: #DC2626;
  --sdg-success: #15803D;
}
html, body, [data-testid="stAppViewContainer"] {
  font-family: "Fira Sans", "Segoe UI", system-ui, sans-serif;
}
[data-testid="stAppViewContainer"] { background: var(--sdg-bg); }
h1, h2, h3, h4 { font-family: "Fira Sans", "Segoe UI", sans-serif; color: #1E3A8A; }
code { font-family: "Fira Code", Consolas, monospace; }
[data-testid="stSidebar"] { background: #FFFFFF; border-right: 1px solid var(--sdg-border); }
[data-testid="stSidebar"] h1 { font-size: 1.35rem; margin-bottom: 0; }
[data-testid="stMainBlockContainer"] { padding-top: 1.5rem; }
.stButton > button, .stDownloadButton > button {
  border-radius: 10px;
  min-height: 2.65rem;
  font-weight: 600;
  transition: background-color 150ms ease, border-color 150ms ease, box-shadow 150ms ease;
}
.stButton > button:focus-visible, .stDownloadButton > button:focus-visible {
  outline: 3px solid #93C5FD;
  outline-offset: 2px;
}
[data-testid="stVerticalBlockBorderWrapper"] { border-radius: 12px; }
[data-testid="stExpander"] details { border-color: var(--sdg-border); border-radius: 10px; background: #FFFFFF; }
.sdg-stepper {
  display: flex; flex-wrap: wrap; align-items: center; gap: 8px;
  margin: 0 0 1.25rem 0;
}
.sdg-step {
  display: inline-flex; align-items: center; gap: 8px;
  padding: 7px 12px; border-radius: 999px;
  border: 1px solid var(--sdg-border); background: #FFFFFF;
  color: var(--sdg-muted); font-size: 0.86rem; font-weight: 600;
}
.sdg-step .n {
  display: inline-flex; align-items: center; justify-content: center;
  width: 22px; height: 22px; border-radius: 50%;
  background: #E2E8F0; color: #334155; font-size: 0.78rem;
}
.sdg-step.done { color: var(--sdg-primary); border-color: #BFDBFE; background: #EFF6FF; }
.sdg-step.done .n { background: var(--sdg-primary); color: #FFFFFF; }
.sdg-step.current {
  color: #FFFFFF; background: var(--sdg-primary); border-color: var(--sdg-primary);
  box-shadow: 0 0 0 3px var(--sdg-border);
}
.sdg-step.current .n { background: #FFFFFF; color: var(--sdg-primary); }
.sdg-step-sep { color: #94A3B8; font-size: 0.9rem; }
.sdg-callout {
  border: 1px solid var(--sdg-border); border-left: 4px solid var(--sdg-primary);
  border-radius: 10px; padding: 12px 14px; background: #FFFFFF; margin: 0.4rem 0 0.85rem 0;
}
.sdg-callout.warn { border-color: #FDE68A; border-left-color: var(--sdg-accent); background: #FFFBEB; }
.sdg-callout.danger { border-color: #FECACA; border-left-color: var(--sdg-danger); background: #FEF2F2; }
.sdg-callout.ok { border-color: #BBF7D0; border-left-color: var(--sdg-success); background: #F0FDF4; }
.sdg-callout-title { font-weight: 700; color: var(--sdg-text); margin-bottom: 2px; }
.sdg-callout-body { color: var(--sdg-muted); font-size: 0.92rem; line-height: 1.45; }
.sdg-badge {
  display: inline-block; padding: 2px 9px; border-radius: 999px;
  font-size: 0.75rem; font-weight: 700; line-height: 1.5; white-space: nowrap;
}
.sdg-badge.block { background: #FEE2E2; color: #991B1B; }
.sdg-badge.review { background: #FEF3C7; color: #92400E; }
.sdg-badge.info { background: #DBEAFE; color: #1E40AF; }
.sdg-badge.ai { background: #EDE9FE; color: #5B21B6; }
.sdg-badge.rule { background: #E2E8F0; color: #334155; }
.sdg-badge.neutral { background: #F1F5F9; color: #334155; }
.sdg-badge.ok { background: #DCFCE7; color: #166534; }
.sdg-badge.warn { background: #FEF3C7; color: #92400E; }
.sdg-detail-title { font-size: 1.3rem; font-weight: 700; color: #1E3A8A; line-height: 1.25; margin: 6px 0 2px 0; }
.sdg-muted { color: var(--sdg-muted); font-size: 0.86rem; }
.sdg-kv { width: 100%; border-collapse: collapse; font-size: 0.88rem; }
.sdg-kv th {
  text-align: left; color: var(--sdg-muted); font-weight: 600;
  width: 42%; padding: 4px 8px 4px 0; vertical-align: top;
}
.sdg-kv td { padding: 4px 0; color: var(--sdg-text); word-break: break-word; vertical-align: top; }
@media (max-width: 900px) {
  [data-testid="stMainBlockContainer"] { padding-left: 1rem; padding-right: 1rem; }
  .sdg-step-sep { display: none; }
}
@media (prefers-reduced-motion: reduce) {
  * { transition: none !important; animation: none !important; }
}
</style>"""


def inject_theme() -> None:
    st.markdown(THEME_CSS, unsafe_allow_html=True)


def _display(value: object) -> str:
    if value is None:
        return "—"
    text = str(value).strip()
    if text.lower() in {"", "nan", "none", "<na>"}:
        return "—"
    return escape(text)


def pill(text: object, tone: str = "neutral") -> str:
    allowed = {"block", "review", "info", "ai", "rule", "neutral", "ok", "warn"}
    safe_tone = tone if tone in allowed else "neutral"
    return f'<span class="sdg-badge {safe_tone}">{_display(text)}</span>'


def severity_badge(severity: object) -> str:
    key = str(severity or "").upper()
    label = SEVERITY_LABELS.get(key, key or "—")
    tone = {"BLOCK": "block", "REVIEW": "review", "INFO": "info"}.get(key, "neutral")
    return pill(label, tone)


def callout(title: object, body: object, tone: str = "info") -> str:
    safe_tone = tone if tone in {"info", "warn", "danger", "ok"} else "info"
    return (
        f'<div class="sdg-callout {safe_tone}" role="note">'
        f'<div class="sdg-callout-title">{_display(title)}</div>'
        f'<div class="sdg-callout-body">{_display(body)}</div>'
        "</div>"
    )


def stepper(current: int) -> None:
    parts = ['<div class="sdg-stepper" role="list" aria-label="Tiến trình kiểm tra">']
    for index, label in enumerate(STEP_LABELS, start=1):
        if index < current:
            cls = "done"
        elif index == current:
            cls = "current"
        else:
            cls = ""
        aria = ' aria-current="step"' if index == current else ""
        parts.append(
            f'<div class="sdg-step {cls}" role="listitem"{aria}>'
            f'<span class="n">{index}</span><span>{escape(label)}</span></div>'
        )
        if index < len(STEP_LABELS):
            parts.append('<span class="sdg-step-sep" aria-hidden="true">→</span>')
    parts.append("</div>")
    st.markdown("".join(parts), unsafe_allow_html=True)


def category_of(rule_id: str, rules: dict) -> str:
    group = (rules.get("groups") or {}).get(rule_id, "schema")
    if group in {"key", "format", "duplicate"}:
        return "key"
    if group == "unit":
        return "unit"
    if group == "period":
        return "period"
    return "schema"


def severity_rank(severity: object) -> int:
    return SEVERITY_ORDER.get(str(severity or "").upper(), 9)


def compare_units(unit_a: object, unit_b: object) -> dict:
    a = str(unit_a or "").strip().upper()
    b = str(unit_b or "").strip().upper()
    missing = ("", UNIT_UNKNOWN)
    if a in missing or b in missing:
        return {
            "status": "unknown",
            "tone": "info",
            "title": "Chưa đủ đơn vị để so sánh",
            "body": (
                "Chọn hoặc nhập đơn vị cho cả hai nguồn. Nếu để trống, hệ thống coi là "
                f"{UNIT_UNKNOWN} và sẽ chặn so sánh giá trị."
            ),
        }
    if a == b:
        return {
            "status": "same",
            "tone": "ok",
            "title": f"Cùng đơn vị: {a}",
            "body": "Hệ thống sẽ so sánh giá trị hai nguồn sau khi ghép khóa.",
        }
    return {
        "status": "different",
        "tone": "warn",
        "title": f"Đơn vị hai nguồn khác nhau: A = {a}, B = {b}",
        "body": (
            "Hệ thống vẫn kiểm tra thiếu kỳ và sai khóa, nhưng sẽ chặn so sánh giá trị "
            "và tạo cảnh báo BLOCK cho chỉ tiêu này."
        ),
    }


def kv_html(rows: list[tuple[str, object]]) -> str:
    cells = "".join(
        f"<tr><th>{escape(str(label))}</th><td>{_display(value)}</td></tr>"
        for label, value in rows
    )
    return f'<table class="sdg-kv">{cells}</table>'


def raw_row_html(row: dict) -> str:
    pairs: list[tuple[str, object]] = [
        ("Tệp / dòng CSV", f"{row.get('source_file', '—')} · dòng {row.get('source_row', '—')}"),
        ("Mã gốc", row.get("entity_code_raw")),
        ("Tên gốc", row.get("entity_name_raw")),
        ("Năm", row.get("year_raw")),
        ("Giá trị gốc", row.get("value_raw")),
        ("Đơn vị", row.get("unit_raw")),
    ]
    for key, label in (("indicator_raw", "Chỉ tiêu"), ("dimensions_raw", "Chiều phân tổ")):
        text = str(row.get(key) or "").strip()
        if text and text.lower() not in {"nan", "none"}:
            pairs.append((label, text))
    return kv_html(pairs)
