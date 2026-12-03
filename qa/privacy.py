"""Kiểm tra hai bảng chỉ chứa số liệu tổng hợp, không có dữ liệu cá nhân."""

from __future__ import annotations

import re

import pandas as pd

from . import ingest

BLOCK_TOKENS = {
    "email", "sdt", "phone", "dien_thoai", "cccd", "cmnd", "passport",
    "ngay_sinh", "dob", "dia_chi", "address", "gioi_tinh", "hoten", "ho_ten",
}

EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE = re.compile(r"^(?:\+84|0)\d{9,10}$")
CCCD = re.compile(r"^\d{12}$")
CMND = re.compile(r"^\d{9}$")
DATE = re.compile(r"^\d{1,2}[/-]\d{1,2}[/-]\d{4}$")


def _column_is_personal(column: str) -> bool:
    tokens = set(ingest.norm_key(column).split("_"))
    if tokens & BLOCK_TOKENS:
        return True
    return "ho" in tokens and "ten" in tokens


def scan(df: pd.DataFrame) -> list[dict]:
    """Trả danh sách phát hiện; level='block' là chặn ghép."""
    findings: list[dict] = []
    for column in df.columns:
        if _column_is_personal(str(column)):
            findings.append({
                "level": "block", "column": str(column),
                "message": f"Cột '{column}' giống dữ liệu cá nhân — không được ghép.",
            })
            continue
        hits = 0
        for value in df[column].astype(str).head(500):
            text = value.strip()
            if not text:
                continue
            if (EMAIL.search(text) or PHONE.fullmatch(text) or CCCD.fullmatch(text)
                    or CMND.fullmatch(text) or DATE.fullmatch(text)):
                hits += 1
                if hits >= 2:
                    break
        if hits >= 2:
            findings.append({
                "level": "block", "column": str(column),
                "message": f"Cột '{column}' chứa giá trị giống email/SĐT/CCCD/ngày sinh.",
            })
    return findings


def is_blocked(findings: list[dict]) -> bool:
    return any(f["level"] == "block" for f in findings)
