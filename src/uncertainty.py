"""Nhận diện nội dung chưa chắc chắn / dự báo và mốc thời gian của hồ sơ."""
from __future__ import annotations

import re

from .models import Chunk, Claim, DocVersion

CUES: list[str] = [
    "is believed", "believed to be", "likely", "expected", "estimated",
    "preliminary", "projected", "projection", "outlook", "remains uncertain",
    "risks", "risk", "not guaranteed", "may", "could", "should", "optimistic",
    "if ", "concern", "uncertain", "assumed", "approximately", "around",
]
_CUE_RE = re.compile(
    r"\b(" + "|".join(re.escape(cue).strip() for cue in CUES) + r")\b", re.IGNORECASE
)
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")


def flags_for_text(text: str) -> list[str]:
    """Trả về các cụm dè dặt xuất hiện trong text."""
    return sorted({match.group(0).lower().strip() for match in _CUE_RE.finditer(text)})


def uncertainty_flags(chunks: list[Chunk]) -> list[str]:
    """Cờ chưa chắc chắn theo từng câu, kèm phiên bản và trang."""
    flags: list[str] = []
    for chunk in chunks:
        if chunk.section not in ("storyline", "no_storyline", "table_or_chart"):
            continue
        for sentence in SENTENCE_RE.split(chunk.text):
            found = flags_for_text(sentence)
            if found:
                flags.append(
                    f"[{chunk.version_id}, tr.{chunk.page}] Nguồn dùng ngôn từ dè dặt "
                    f"({', '.join(found)}): \"{sentence.strip()[:160]}\""
                )
                break  # mỗi chunk một cảnh báo là đủ
    return flags


def timeline(version: DocVersion, claims: list[Claim]) -> dict:
    """Mốc thời gian: ngày tham chiếu của hồ sơ và các năm dữ liệu."""
    years = sorted({claim.year for claim in claims if claim.year})
    reference = version.reference_date or "không ghi rõ"
    text = f"Hồ sơ {version.version_id} tính đến {reference}."
    if years:
        text += f" Các năm dữ liệu xuất hiện: {', '.join(str(y) for y in years)}."
    return {"reference_date": reference, "years": years, "text_vi": text}


def time_question_answer(version: DocVersion, claims: list[Claim]) -> str:
    """Câu trả lời cho câu hỏi 'dữ liệu tính đến khi nào'."""
    info = timeline(version, claims)
    return (
        f"{info['text_vi']} Số liệu trong câu trả lời phải ghi rõ năm của từng "
        "đại lượng; không so sánh trực tiếp các năm khác nhau."
    )
