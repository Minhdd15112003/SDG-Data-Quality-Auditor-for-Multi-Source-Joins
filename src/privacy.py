"""Che thông tin cá nhân trước khi hiển thị / gửi LLM / xuất bản.

Chỉ trả về thống kê số mục bị che, không lưu nội dung gốc.
"""
from __future__ import annotations

import re

from .models import Chunk

EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
SOCIAL = re.compile(
    r"https?://(?:www\.)?(?:linkedin\.com|facebook\.com|twitter\.com|x\.com|instagram\.com)/[^\s)]+",
    re.IGNORECASE,
)
VN_PHONE = re.compile(
    r"(?<![\d.])(?:\+?84|0)(?:[ .-]?\d){9,10}(?![\d.])|\(0\d{2,3}\)\s?\d{3,4}[\s.-]?\d{3,4}(?![\d.])"
)
INTL_PHONE = re.compile(
    r"(?<![\d.])\+\d{1,3}[ .-]\d{2,4}(?:[ .-]\d{2,4}){1,3}(?![\d.])"
)
AUTHOR_LINE = re.compile(r"(Storyline author\(s\)/contributor\(s\):)\s*(.+)", re.IGNORECASE)
CONTACT_LINE = re.compile(
    r"((?:Người liên hệ|Contact person|Người phụ trách)\s*:)\s*(.+)", re.IGNORECASE
)
MASK = "[ĐÃ-ẨN]"
NAME_MASK = "[TÊN-ĐÃ-ẨN]"


def _redact_authors(match: re.Match) -> str:
    """Giữ tên cơ quan, thay tên người trong dòng tác giả."""
    header, rest = match.group(1), match.group(2)
    kept: list[str] = []
    for entry in rest.split(";"):
        entry = entry.strip().rstrip(".")
        if not entry:
            continue
        if "," in entry:
            affiliation = entry.rsplit(",", 1)[1].strip()
            kept.append(f"{NAME_MASK} ({affiliation})" if affiliation else NAME_MASK)
        else:
            kept.append(entry)  # chỉ có tên cơ quan, ví dụ "Open Data Watch"
    return f"{header} " + "; ".join(kept)


def _count(pattern: re.Pattern, text: str) -> int:
    return len(pattern.findall(text))


def redact(text: str) -> tuple[str, dict[str, int]]:
    """Che email, điện thoại, URL cá nhân, tên tác giả.

    Returns:
        (văn bản đã che, thống kê {"email","phone","url","name"})
    """
    stats = {"email": 0, "phone": 0, "url": 0, "name": 0}
    if not text:
        return text, stats

    stats["url"] = _count(SOCIAL, text)
    text = SOCIAL.sub(f"https://{MASK}", text)

    stats["email"] = _count(EMAIL, text)
    text = EMAIL.sub(MASK, text)

    before = VN_PHONE.sub(MASK, text)
    n_phone = _count(VN_PHONE, text)
    text = before
    before = INTL_PHONE.sub(MASK, text)
    n_phone += _count(INTL_PHONE, text)
    text = before
    stats["phone"] = n_phone

    contact = CONTACT_LINE.findall(text)
    if contact:
        stats["name"] += len(contact)
        text = CONTACT_LINE.sub(lambda match: f"{match.group(1)} {NAME_MASK}", text)

    names = AUTHOR_LINE.findall(text)
    if names:
        stats["name"] = sum(
            max(0, len(rest.split(";"))) for _, rest in names
        )
        text = AUTHOR_LINE.sub(_redact_authors, text)

    return text, stats


def redact_chunks(chunks: list[Chunk]) -> tuple[list[Chunk], dict[str, int]]:
    """Che PII tại chỗ trên toàn bộ chunk, gộp thống kê."""
    total = {"email": 0, "phone": 0, "url": 0, "name": 0}
    for chunk in chunks:
        clean, stats = redact(chunk.text)
        chunk.text = clean
        for key, value in stats.items():
            total[key] += value
    return chunks, total


def contains_pii(text: str) -> bool:
    """Dùng cho bài kiểm tra rò rỉ ở bước đánh giá."""
    clean, stats = redact(text)
    return any(stats.values()) and clean != text
