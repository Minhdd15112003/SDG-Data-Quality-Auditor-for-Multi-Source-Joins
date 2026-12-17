"""Quét và chặn dữ liệu cá nhân trước khi nạp/gửi ra ngoài."""

from __future__ import annotations

import re

import pandas as pd

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
PHONE_CONTEXT_RE = re.compile(r"(phone|dien.?thoai|điện.?thoại|mobile|tel|fax|hotline)", re.I)
ID_CONTEXT_RE = re.compile(r"(cccd|cmnd|national.?id|so.?dinh.?danh|passport|ho.?chieu)", re.I)
DOB_CONTEXT_RE = re.compile(r"(dob|birth|sinh|ngay.?sinh|date.?of.?birth)", re.I)
PERSON_CONTEXT_RE = re.compile(r"(person|people|ho.?ten|full.?name|first.?name|last.?name|ten.?nguoi|contact.?name)", re.I)
PHONE_RE = re.compile(r"(?<![\d])(?:\+?\d[\d\s().\-]{7,}\d)(?![\d])")
ID_RE = re.compile(r"^\d{9}$|^\d{12}$")

EXPORT_COLUMNS = [
    "iso3", "year", "indicator", "dimensions",
    "value_a", "value_b", "unit_a", "unit_b",
    "quality_flag", "source_file_a", "source_row_a", "source_file_b", "source_row_b",
]
REVIEW_EXPORT_COLUMNS = [
    "alert_id", "rule_id", "severity", "iso3", "year", "decision", "reason",
    "reviewer", "decision_source", "reviewed_at",
]


class PrivacyError(Exception):
    def __init__(self, findings: list[dict]):
        self.findings = findings
        super().__init__("Phát hiện dữ liệu cá nhân: " + ", ".join(f["column"] for f in findings))


def _redact(text: str) -> str:
    text = str(text)
    if "@" in text:
        local, _, domain = text.partition("@")
        return (local[:1] + "***@") if local else "***@" + domain
    digits = re.sub(r"\D", "", text)
    return "***" + digits[-2:] if digits else "***"


def scan_dataframe(df: pd.DataFrame) -> list[dict]:
    findings: list[dict] = []
    for column in df.columns:
        header = str(column)
        series = df[column].astype(str)
        if EMAIL_RE.search(header):
            findings.append({"column": header, "kind": "email trong tên cột", "count": len(df), "example": _redact(header)})
            continue
        emails = series[series.str.contains(EMAIL_RE, na=False)]
        if len(emails):
            findings.append({"column": header, "kind": "email", "count": int(len(emails)), "example": _redact(emails.iloc[0])})
            continue
        if PHONE_CONTEXT_RE.search(header):
            hits = series[series.str.contains(PHONE_RE, na=False)]
            if len(hits):
                findings.append({"column": header, "kind": "số điện thoại", "count": int(len(hits)), "example": _redact(hits.iloc[0])})
                continue
        if ID_CONTEXT_RE.search(header):
            hits = series[series.str.match(ID_RE, na=False)]
            if len(hits):
                findings.append({"column": header, "kind": "số định danh", "count": int(len(hits)), "example": _redact(hits.iloc[0])})
                continue
        if DOB_CONTEXT_RE.search(header):
            findings.append({"column": header, "kind": "ngày sinh", "count": int(len(df)), "example": _redact(series.iloc[0]) if len(series) else ""})
            continue
        if PERSON_CONTEXT_RE.search(header):
            findings.append({"column": header, "kind": "tên người", "count": int(len(df)), "example": _redact(series.iloc[0]) if len(series) else ""})
    return findings


def assert_safe(df: pd.DataFrame) -> None:
    findings = scan_dataframe(df)
    if findings:
        raise PrivacyError(findings)


def _safe_cell(value: object) -> object:
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return value


def safe_export(df: pd.DataFrame, columns: list[str] | None = None) -> bytes:
    """Xuất CSV chỉ với cột cho phép và vô hiệu hóa công thức độc hại."""
    columns = columns or [c for c in EXPORT_COLUMNS if c in df.columns]
    missing = [c for c in columns if c not in df.columns]
    if missing:
        raise ValueError("Thiếu cột để xuất: " + ", ".join(missing))
    out = df[columns].copy()
    for column in out.columns:
        out[column] = out[column].map(_safe_cell)
    return out.to_csv(index=False, encoding="utf-8-sig").encode("utf-8-sig")
