"""Chuẩn hóa bảng thô về schema chung."""

from __future__ import annotations

import json
import math
import re

import pandas as pd

from src.keys import normalize_code

RAW_COLUMNS = [
    "source_id",
    "source_file",
    "source_row",
    "entity_code_raw",
    "entity_name_raw",
    "year_raw",
    "indicator_raw",
    "dimensions_raw",
    "value_raw",
    "unit_raw",
]

NORMALIZED_COLUMNS = [
    "source_id",
    "source_file",
    "source_row",
    "entity_code_raw",
    "entity_name_raw",
    "iso3",
    "canonical_code",
    "code_scheme",
    "format_note",
    "year",
    "indicator",
    "dimensions",
    "value_raw",
    "value",
    "unit",
    "parse_error",
]

UNIT_UNKNOWN = "UNIT_UNKNOWN"


def parse_number(value: object) -> float | None:
    if value is None:
        return None
    text = str(value).strip().replace(" ", "")
    if text == "":
        return None
    if "," in text and "." not in text:
        text = text.replace(",", ".")
    else:
        text = text.replace(",", "")
    try:
        number = float(text)
    except ValueError:
        return None
    return None if math.isnan(number) else number


def parse_year(value: object) -> int | None:
    number = parse_number(value)
    if number is None:
        return None
    year = int(number)
    return year if 1000 <= year <= 3000 else None


def normalize_dimensions(value: object) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    if not text:
        return ""
    if text.startswith("{"):
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return text
        return "|".join(f"{k}={v}" for k, v in sorted(data.items()))
    return re.sub(r"\s+", " ", text)


def normalize_frame(
    raw: pd.DataFrame,
    *,
    code_scheme: str = "auto",
    indicator_default: str = "UNKNOWN",
    unit_default: str = UNIT_UNKNOWN,
) -> pd.DataFrame:
    """Nhận bảng thô theo RAW_COLUMNS, trả về bảng đã chuẩn hóa.

    Không sửa hay xóa giá trị gốc: value_raw và entity_code_raw luôn được giữ.
    """
    rows: list[dict] = []
    for _, row in raw.iterrows():
        code = normalize_code(row.get("entity_code_raw"), code_scheme)
        year = parse_year(row.get("year_raw"))
        value_raw = row.get("value_raw")
        value = parse_number(value_raw)
        unit = str(row.get("unit_raw") or "").strip().upper() or unit_default
        indicator = str(row.get("indicator_raw") or "").strip() or indicator_default
        parse_error = ""
        if year is None:
            parse_error = "năm không hợp lệ"
        elif value is None:
            parse_error = "giá trị không hợp lệ"
        rows.append({
            "source_id": row.get("source_id"),
            "source_file": row.get("source_file"),
            "source_row": int(row.get("source_row")),
            "entity_code_raw": "" if row.get("entity_code_raw") is None else str(row.get("entity_code_raw")),
            "entity_name_raw": "" if row.get("entity_name_raw") is None else str(row.get("entity_name_raw")),
            "iso3": code.iso3,
            "canonical_code": code.canonical,
            "code_scheme": code.scheme,
            "format_note": code.format_note or "",
            "year": year,
            "indicator": indicator,
            "dimensions": normalize_dimensions(row.get("dimensions_raw")),
            "value_raw": "" if value_raw is None else str(value_raw),
            "value": value,
            "unit": unit,
            "parse_error": parse_error,
        })
    return pd.DataFrame(rows, columns=NORMALIZED_COLUMNS)
