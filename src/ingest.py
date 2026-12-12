"""Nạp PDF thành chunk theo từng chỉ tiêu, giữ số trang 1-based."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import pymupdf

from . import config
from .models import Chunk, DocVersion
from .privacy import redact_chunks

INDICATOR_RE = re.compile(r"^Indicator\s+(\d+\.\d+\.\d+)\s*(.*)$", re.IGNORECASE)
TARGET_RE = re.compile(r"^Target\s+(\d+\.\d+)\s*(.*)$", re.IGNORECASE)
CUSTODIAN_RE = re.compile(r"^Custodian agency\(ies\):\s*(.+)$", re.IGNORECASE)
AUTHOR_RE = re.compile(r"^Storyline author\(s\)/contributor\(s\):", re.IGNORECASE)
FIGURE_RE = re.compile(r"^(figures?|tables?|charts?)\s*[\d&]", re.IGNORECASE)
LEGEND_RE = re.compile(r"\(\d+\.\d+\.\d+\.[a-z]\)", re.IGNORECASE)
YEAR_RE = re.compile(r"\b(19|20)\d{2}\b")
NUMERIC_ONLY_RE = re.compile(r"^[\d.,%&\s\u2013\u2014-]+$")
REFERENCE_DATE_RE = re.compile(r"as of\s+(\d{1,2}\s+\w+\s+\d{4})", re.IGNORECASE)
SKIP_PREFIXES = ("additional resources", "•", "source:", "note:", "notes:")


def normalize_text(text: str) -> str:
    """Chuẩn hóa ký tự lỗi và khoảng trắng (dùng cả khi xác minh trích dẫn)."""
    text = (
        text.replace("\u00ad", "")
        .replace("\u2212", "-")
        .replace("\ufffd", "-")
        .replace("\u2019", "'")
        .replace("\u2018", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\xa0", " ")
    )
    return re.sub(r"\s+", " ", text).strip()


def _is_chart_block(text: str, words: int) -> bool:
    if FIGURE_RE.match(text) or LEGEND_RE.search(text):
        return True
    if words <= 4 and NUMERIC_ONLY_RE.match(text):
        return True
    return words <= 2 and text.isupper()


@dataclass
class _Segment:
    code: str
    title: str = ""
    target: str | None = None
    custodian: str | None = None
    body: list[tuple[int, str]] = field(default_factory=list)
    chart: list[tuple[int, str]] = field(default_factory=list)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _split_long_text(text: str, max_words: int) -> list[str]:
    """Cắt đoạn quá dài theo câu."""
    sentences = re.split(r"(?<=[.!?])\s+", text)
    pieces: list[str] = []
    current: list[str] = []
    for sentence in sentences:
        if len(current) + len(sentence.split()) > max_words and current:
            pieces.append(" ".join(current))
            current = []
        current.append(sentence)
    if current:
        pieces.append(" ".join(current))
    return pieces


def _build_chunks(segments: list[_Segment], version_id: str, pages: dict[str, int]) -> list[Chunk]:
    chunks: list[Chunk] = []
    for segment in segments:
        index = 0
        body = segment.body
        if body:
            buffer: list[tuple[int, str]] = []
            words = 0
            for page, text in body:
                buffer.append((page, text))
                words += len(text.split())
                if words >= config.CHUNK_MIN_WORDS:
                    text_out = " ".join(t for _, t in buffer)
                    if index == 0:
                        text_out = f"Indicator {segment.code} {segment.title}. {text_out}"
                    chunks.append(
                        Chunk(
                            chunk_id=f"{version_id}-p{buffer[0][0]}-{segment.code}-{index}",
                            version_id=version_id,
                            page=buffer[0][0],
                            indicator=segment.code,
                            target=segment.target,
                            custodian=segment.custodian,
                            text=normalize_text(text_out),
                            section="storyline",
                        )
                    )
                    index += 1
                    tail = text_out.split()[-config.CHUNK_OVERLAP_WORDS :]
                    buffer = [(buffer[-1][0], " ".join(tail))]
                    words = len(tail)
            if len(buffer) > 1 or (buffer and index == 0):
                text_out = " ".join(t for _, t in buffer)
                if index == 0:
                    text_out = f"Indicator {segment.code} {segment.title}. {text_out}"
                chunks.append(
                    Chunk(
                        chunk_id=f"{version_id}-p{buffer[0][0]}-{segment.code}-{index}",
                        version_id=version_id,
                        page=buffer[0][0],
                        indicator=segment.code,
                        target=segment.target,
                        custodian=segment.custodian,
                        text=normalize_text(text_out),
                        section="storyline",
                    )
                )
        else:
            custodian = segment.custodian or "not listed"
            chunks.append(
                Chunk(
                    chunk_id=f"{version_id}-p{pages.get(segment.code, 0)}-{segment.code}-n",
                    version_id=version_id,
                    page=pages.get(segment.code, 0),
                    indicator=segment.code,
                    target=segment.target,
                    custodian=segment.custodian,
                    text=(
                        f"Indicator {segment.code} {segment.title}. "
                        f"No storyline was provided for this indicator. "
                        f"Custodian agency(ies): {custodian}."
                    ),
                    section="no_storyline",
                )
            )
        if segment.chart:
            page = segment.chart[0][0]
            text_out = " ".join(t for _, t in segment.chart)
            chunks.append(
                Chunk(
                    chunk_id=f"{version_id}-p{page}-{segment.code}-chart",
                    version_id=version_id,
                    page=page,
                    indicator=segment.code,
                    target=segment.target,
                    custodian=segment.custodian,
                    text=normalize_text(text_out),
                    section="table_or_chart",
                )
            )
    return chunks


def _fix_no_storyline_pages(chunks: list[Chunk]) -> None:
    """Đảm bảo chunk no_storyline có số trang hợp lệ."""
    for chunk in chunks:
        if chunk.section == "no_storyline" and chunk.page <= 0:
            chunk.page = 1


def load_pdf(path: Path | str, version_id: str = "v1", label: str = "Bản gốc") -> tuple[DocVersion, list[Chunk]]:
    """Đọc một PDF và trả về (DocVersion, danh sách Chunk)."""
    path = Path(path)
    document = pymupdf.open(path)
    segments: list[_Segment] = []
    by_code: dict[str, _Segment] = {}
    current: _Segment | None = None
    pending_target: str | None = None
    image_pages: list[int] = []
    meta_text = ""
    reference_date = None
    segment_page: dict[str, int] = {}

    for page_number, page in enumerate(document, start=1):
        raw = normalize_text(page.get_text("text"))
        if page_number == 1:
            meta_text = raw[:1200]
            match = REFERENCE_DATE_RE.search(raw)
            if match:
                reference_date = match.group(1)
            continue
        if page_number == 2:
            continue  # mục lục: không dùng để trả lời
        if ("figure" in raw.lower() or "chart" in raw.lower()) and page.get_images():
            image_pages.append(page_number)

        blocks = page.get_text("blocks", sort=True)
        for block in blocks:
            text = normalize_text(block[4])
            if not text:
                continue
            if block[1] > page.rect.height * 0.94 and re.match(r"^\d+\s", text):
                continue  # footnote cuối trang
            lowered = text.lower()
            if lowered.startswith(SKIP_PREFIXES) or text.startswith("•"):
                continue

            target_match = TARGET_RE.match(text)
            if target_match:
                pending_target = f"Target {target_match.group(1)} {target_match.group(2)}".strip()
                continue

            indicator_match = INDICATOR_RE.match(text)
            if indicator_match:
                code = indicator_match.group(1)
                if code in by_code:
                    current = by_code[code]
                else:
                    current = _Segment(
                        code=code,
                        title=indicator_match.group(2).strip(),
                        target=pending_target,
                    )
                    segments.append(current)
                    by_code[code] = current
                    segment_page[code] = page_number
                continue

            custodian_match = CUSTODIAN_RE.match(text)
            if custodian_match and current is not None:
                current.custodian = custodian_match.group(1).strip()
                continue
            if AUTHOR_RE.match(text):
                continue  # tác giả không cần cho phân tích, đã che ở bước redact
            if current is None:
                continue

            words = len(text.split())
            if _is_chart_block(text, words):
                current.chart.append((page_number, text))
            elif words >= 5:
                if words > config.CHUNK_MAX_WORDS:
                    for piece in _split_long_text(text, config.CHUNK_MAX_WORDS):
                        current.body.append((page_number, piece))
                else:
                    current.body.append((page_number, text))

    chunks = _build_chunks(segments, version_id, segment_page)
    _fix_no_storyline_pages(chunks)
    chunks, _ = redact_chunks(chunks)

    if meta_text:
        chunks.append(
            Chunk(
                chunk_id=f"{version_id}-p1-meta",
                version_id=version_id,
                page=1,
                indicator=None,
                target=None,
                custodian=None,
                text=meta_text,
                section="meta",
            )
        )
    chunks.append(
        Chunk(
            chunk_id=f"{version_id}-p2-toc",
            version_id=version_id,
            page=2,
            indicator=None,
            target=None,
            custodian=None,
            text="Table of contents of the Extended Report 2026 (not used for answering).",
            section="toc",
        )
    )

    version = DocVersion(
        version_id=version_id,
        label=label,
        file_name=path.name,
        sha256=_sha256(path),
        loaded_at=datetime.now().isoformat(timespec="seconds"),
        n_pages=document.page_count,
        reference_date=reference_date,
        indicators_in_scope=[s.code for s in segments],
        image_pages=sorted(set(image_pages)),
    )
    return version, chunks


def with_synthetic_flag(version: DocVersion, label: str = "PHIÊN BẢN MÔ PHỎNG") -> DocVersion:
    """Đánh dấu phiên bản mô phỏng (dùng cho v2 sinh tự động)."""
    version.synthetic = True
    version.label = label
    return version
