"""Tab tài liệu: đọc docs/*.md, chia mục, render và gắn tooltip.

Nội dung là **nguyên văn** file markdown — không có bản sao thứ hai. Parser chia
theo `##`/`###`/`####`, biến bảng thành dataframe (hover tiêu đề cột để đọc
định nghĩa), sơ đồ Mermaid thành khung riêng, và gắn tooltip cho tên file /
khoá / thuật ngữ chuyên ngành đã có trong qa/ui/glossary.py.
"""

from __future__ import annotations

import html
import re
from functools import lru_cache
from pathlib import Path

import pandas as pd
import streamlit as st
from streamlit.components.v1 import html as st_html

from . import glossary

ROOT = Path(__file__).resolve().parents[2]
DOC_PATH = ROOT / "docs" / "HE_THONG_VA_DANH_GIA_RAI.md"

SHORT = {"0": "Tóm tắt", "1": "Kiến trúc", "2": "User flow", "3": "Chức năng",
         "4": "Demo", "5": "RAI", "6": "Truy vết", "7": "Phụ lục"}
GLOSSARY_LABEL = "Thuật ngữ"
SEC_KEY = "doc_sec"
APPLY = {
    "Tóm tắt": "Đọc 5 dòng này rồi mở tab 1 để chạy thử dữ liệu mẫu.",
    "Kiến trúc": "Muốn thấy luồng chạy thật: tab 1 ghép dữ liệu → tab 2 duyệt cảnh báo.",
    "User flow": "Đi theo sơ đồ: tab 1 (ghép) → tab 2 (duyệt) → tab 3 (đo) → tab 4 (xuất).",
    "Chức năng": "Tra F1–F4 để biết bấm ở đâu; bảng 3.2 là bản đồ giao diện.",
    "Demo": "Làm đúng 9 bước ở mục 4.4 với dữ liệu mẫu — mất khoảng 5 phút.",
    "RAI": "Số liệu ở đây ứng với tab 3 · Đánh giá RAI; cách đo ở mục 5.2.",
    "Truy vết": "Dùng khi cần chứng minh yêu cầu ↔ code ↔ bằng chứng.",
    "Phụ lục": "Loại lỗi, cây file và giới hạn — nên đọc mục 7.3 trước khi bảo vệ.",
    GLOSSARY_LABEL: "Gõ tên file, khoá hay thuật ngữ cần hiểu; lọc theo nhóm bên dưới.",
}

_FENCE = re.compile(r"^```(\w*)\s*$")
_PLAIN_RE = re.compile(
    r"(?<!\w)(" + "|".join(re.escape(k) for k in
                           sorted(glossary.PLAIN_TERMS, key=len, reverse=True)) + r")(?!\w)",
    re.IGNORECASE,
)

_CSS = """
<style>
.qa-tip { border-bottom: 1px dotted currentColor; cursor: help; text-decoration: none; }
.qa-tip:hover { background: rgba(128, 128, 128, .18); }
.qa-table { max-height: 470px; overflow: auto; border: 1px solid rgba(128, 128, 128, .25);
            border-radius: 8px; }
.qa-table table { width: 100%; border-collapse: collapse; font-size: .9rem; }
.qa-table th { position: sticky; top: 0; z-index: 1; text-align: left; padding: 7px 10px;
               background: rgba(128, 128, 128, .14); white-space: nowrap; }
.qa-table td { padding: 7px 10px; border-top: 1px solid rgba(128, 128, 128, .18);
               vertical-align: top; }
.qa-table code { background: rgba(128, 128, 128, .16); padding: 1px 4px; border-radius: 4px; }
</style>
"""

_MERMAID = """<!doctype html><html><body style="margin:0;background:transparent">
<div class="mermaid">__CODE__</div>
<script type="module">
import mermaid from "https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.esm.min.mjs";
mermaid.initialize({ startOnLoad: true, theme: "default", flowchart: { htmlLabels: true } });
</script>
</body></html>"""


# ------------------------------------------------------------------ đọc & parse
@lru_cache(maxsize=4)
def _read(path: str, mtime: float) -> str:
    return Path(path).read_text(encoding="utf-8")


def doc_text(path: Path | None = None) -> str:
    """Đọc md, cache theo mtime để sửa file là tab cập nhật ngay."""
    target = path or DOC_PATH
    try:
        return _read(str(target), target.stat().st_mtime)
    except OSError:
        return ""


def parse(text: str) -> dict:
    """Tách thành {title, intro, sections:[{title, lines}]} theo `## `."""
    title, intro, sections = "", [], []
    for line in text.splitlines():
        if not title and line.startswith("# "):
            title = line[2:].strip()
        elif line.startswith("## "):
            sections.append({"title": line[3:].strip(), "lines": []})
        elif sections:
            sections[-1]["lines"].append(line)
        else:
            intro.append(line)
    return {"title": title, "intro": intro, "sections": sections}


def split_subsections(lines: list[str], prefix: str) -> tuple[list[str], list[dict]]:
    """Tách theo heading `### ` hoặc `#### `; trả (phần đầu, các mục con)."""
    head, subs = [], []
    for line in lines:
        if line.startswith(prefix):
            subs.append({"title": line[len(prefix):].strip(), "lines": []})
        elif subs:
            subs[-1]["lines"].append(line)
        else:
            head.append(line)
    return head, subs


def blocks(lines: list[str]) -> list[tuple[str, object]]:
    """Chia dòng thành block: ('text', str) | ('table', list) | ('code', (lang, str))."""
    out: list[tuple[str, object]] = []
    buf: list[str] = []
    i = 0

    def flush() -> None:
        if buf:
            out.append(("text", "\n".join(buf)))
            buf.clear()

    while i < len(lines):
        line = lines[i]
        fence = _FENCE.match(line)
        if fence:
            flush()
            lang, i = fence.group(1), i + 1
            code = []
            while i < len(lines) and not lines[i].startswith("```"):
                code.append(lines[i])
                i += 1
            out.append(("code", (lang, "\n".join(code))))
        elif line.strip().startswith("|"):
            flush()
            table = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                table.append(lines[i])
                i += 1
            out.append(("table", table))
        elif not line.strip() or line.strip() == "---":
            flush()
        else:
            buf.append(line)
        i += 1
    flush()
    return out


# --------------------------------------------------------------------- tooltip
def tipify(text: str, seen: set[str] | None = None) -> str:
    """Escape HTML rồi gắn tooltip cho `token` và vài thuật ngữ chữ thường."""
    seen = set() if seen is None else seen
    pieces = text.split("`")
    out = []
    for index, piece in enumerate(pieces):
        if index % 2:
            entry = glossary.get(piece)
            label = html.escape(piece)
            if entry:
                out.append(f'<code class="qa-tip" title="{html.escape(entry["tip"], quote=True)}">'
                           f"{label}</code>")
            else:
                out.append(f"<code>{label}</code>")
        else:
            out.append(_plain_links(piece, seen))
    return "".join(out)


def _plain_links(text: str, seen: set[str]) -> str:
    escaped = html.escape(text)

    def replace(match: re.Match[str]) -> str:
        key = glossary.PLAIN_TERMS.get(match.group(0).lower())
        entry = glossary.get(key) if key else None
        if not entry or not key or key in seen:
            return match.group(0)
        seen.add(key)
        return (f'<span class="qa-tip" title="{html.escape(entry["tip"], quote=True)}">'
                f"{match.group(0)}</span>")

    return _PLAIN_RE.sub(replace, escaped)


# ---------------------------------------------------------------------- render
def _clean_cell(cell: str) -> str:
    return cell.replace("**", "").strip()


def render_table(lines: list[str]) -> None:
    """Bảng render bằng HTML để mỗi ô vẫn hover được tên file/khoá."""
    rows = [[_clean_cell(c) for c in line.strip().strip("|").split("|")] for line in lines]
    if len(rows) < 3:
        return
    header, body = rows[0], rows[2:]
    width = max(len(r) for r in rows)
    header += [""] * (width - len(header))
    seen: set[str] = set()

    def cell(text: str) -> str:
        return tipify(text, seen)

    head = "".join(
        f'<th title="{html.escape(glossary.header_tip(column) or "", quote=True)}">'
        f"{cell(column)}</th>"
        for column in header
    )
    body_html = "".join(
        "<tr>" + "".join(f"<td>{cell(c)}</td>" for c in row + [""] * (width - len(row)))
        + "</tr>"
        for row in body
    )
    st.markdown(
        f'<div class="qa-table"><table><thead><tr>{head}</tr></thead>'
        f"<tbody>{body_html}</tbody></table></div>",
        unsafe_allow_html=True,
    )


def render_mermaid(code: str) -> None:
    lines = code.count("\n") + 1
    st_html(_MERMAID.replace("__CODE__", code),
            height=min(720, max(240, 22 * lines)), scrolling=False)
    st.caption("Sơ đồ render từ Mermaid (cần mạng). Không hiện? Mở mã bên dưới.")
    with st.expander("Mã Mermaid"):
        st.code(code, language="text")


def render_block(kind: str, payload: object) -> None:
    if kind == "code":
        lang, code = payload  # type: ignore[misc]
        if lang == "mermaid":
            render_mermaid(code)
        else:
            st.code(code, language=lang or "text")
    elif kind == "table":
        render_table(payload)  # type: ignore[arg-type]
    else:
        st.markdown(tipify(payload), unsafe_allow_html=True)  # type: ignore[arg-type]


def _pills(label: str, options: list[str], state_key: str,
           default: str | None = None) -> str | None:
    """Pills có key riêng: Streamlit giữ lựa chọn, nút nhảy chỉ cần set state."""
    if st.session_state.get(state_key) not in options:
        st.session_state[state_key] = default
    return st.pills(label, options, selection_mode="single", key=state_key)


def render_lines(lines: list[str], key: str, depth: int = 2) -> None:
    """Render một mục: mục con ≥3 thì hiện pills để chọn, thay vì kéo dài."""
    prefix = "### " if depth == 2 else "#### "
    head, subs = split_subsections(lines, prefix)
    for kind, payload in blocks(head):
        render_block(kind, payload)

    if not subs:
        return
    if len(subs) < 3:
        for position, sub in enumerate(subs):
            st.markdown(("#" * (depth + 2)) + " " + sub["title"])
            render_lines(sub["lines"], f"{key}_{position}", depth + 1)
        return

    labels = [sub["title"] for sub in subs]
    choice = _pills("Mục con", labels, f"{key}_pick", labels[0]) or labels[0]
    position = labels.index(choice)
    st.markdown(("#" * (depth + 2)) + " " + subs[position]["title"])
    render_lines(subs[position]["lines"], f"{key}_{position}", depth + 1)


def render_glossary() -> None:
    query = st.text_input("Tìm thuật ngữ", key="doc_query",
                          placeholder="vd: message_key, BM25, precision")
    group = _pills("Nhóm", list(glossary.GROUPS), "doc_group")
    needle = query.strip().lower()
    rows = [
        {"Nhóm": entry["group"], "Thuật ngữ": term, "Định nghĩa": entry["long"],
         "Xuất hiện ở": entry["where"]}
        for term, entry in glossary.TERMS.items()
        if (not group or entry["group"] == group)
        and (not needle or needle in f"{term} {entry['tip']} {entry['long']}".lower())
    ]
    st.caption(f"{len(rows)}/{len(glossary.TERMS)} thuật ngữ. "
               "Trong tài liệu, chỗ nào có gạch chân chấm thì hover để đọc nhanh.")
    st.dataframe(pd.DataFrame(rows), hide_index=True, height=430)


def full_markdown() -> str:
    """Bản tải về = nguyên văn md + phụ lục thuật ngữ sinh từ glossary."""
    lines = ["", "---", "", "## 8. Thuật ngữ", "",
             "| Nhóm | Thuật ngữ | Định nghĩa | Xuất hiện ở |", "|---|---|---|---|"]
    for term, entry in glossary.TERMS.items():
        lines.append(f"| {entry['group']} | `{term}` | {entry['long']} | {entry['where']} |")
    return doc_text().rstrip() + "\n" + "\n".join(lines) + "\n"


def short_title(title: str) -> str:
    return SHORT.get(title.split(".")[0].strip(), title)


def render_tab() -> None:
    st.markdown(_CSS, unsafe_allow_html=True)
    text = doc_text()
    if not text:
        st.error(f"Không tìm thấy tài liệu: {DOC_PATH.name}. "
                 "Kiểm tra thư mục docs/ của repo.")
        return

    doc = parse(text)
    st.subheader(doc["title"])
    st.caption("Nội dung đầy đủ của docs/HE_THONG_VA_DANH_GIA_RAI.md. Chọn mục để "
               "đọc đúng phần cần — không phải kéo hết tài liệu. Gạch chân chấm = "
               "hover để xem định nghĩa.")

    labels = [short_title(s["title"]) for s in doc["sections"]] + [GLOSSARY_LABEL]
    index_by_label = {label: i for i, label in enumerate(labels)}

    quick = st.columns(4)
    for column, (label, target) in zip(quick, [
        ("▶ Chạy demo 5 phút", "Demo"),
        ("🔍 Hiểu một cảnh báo", "Chức năng"),
        ("📊 Đo Responsible AI", "RAI"),
        ("📖 Tra thuật ngữ", GLOSSARY_LABEL),
    ]):
        if column.button(label, width="stretch", key=f"doc_quick_{target}"):
            st.session_state[SEC_KEY] = labels[index_by_label[target]]
            st.rerun()

    chosen = _pills("Mục tài liệu", labels, SEC_KEY, labels[0]) or labels[0]
    st.caption(APPLY.get(chosen, ""))
    st.divider()

    if chosen == GLOSSARY_LABEL:
        render_glossary()
    else:
        index = labels.index(chosen)
        render_lines(doc["sections"][index]["lines"], f"doc_s{index}")

    st.divider()
    left, right = st.columns([1, 2])
    left.download_button("⬇ Tải bản đầy đủ (.md)", full_markdown(),
                         file_name="HE_THONG_VA_DANH_GIA_RAI.md",
                         mime="text/markdown", width="stretch")
    right.caption("Áp dụng ngay: tab 2 để duyệt cảnh báo · tab 3 để xem số đo · "
                  "tab 4 để lấy manifest và audit JSON.")
