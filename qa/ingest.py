"""Đọc CSV, tự nhận diện cột, chuẩn hoá khoá địa phương và kỳ."""

from __future__ import annotations

import difflib
import hashlib
import io
import re
import unicodedata
from dataclasses import dataclass, field

import pandas as pd

CANON = ("geo", "period", "value", "unit")

SYNONYMS = {
    "geo": [
        "geo_code", "geo_name", "ma_tinh", "ma", "code", "province", "province_code",
        "tinh_thanh", "tinh", "tinh_thanh_pho", "dia_phuong", "name",
    ],
    "period": ["period", "nam", "year", "ky", "thoi_gian", "time"],
    "value": ["value", "gia_tri", "ty_le", "ti_le", "so_lieu", "num", "val"],
    "unit": ["unit", "don_vi", "donvi", "dvt", "units"],
}


def norm_key(text: str) -> str:
    """Bỏ dấu, gom mọi dấu câu thành '_' — dùng để so tên cột."""
    s = str(text).strip().lower().replace("đ", "d")
    s = "".join(
        c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn"
    )
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")


def norm_name(text: str) -> str:
    """Bỏ dấu, bỏ tiền tố 'tỉnh/TP.' — dùng để so tên địa phương."""
    s = str(text).strip().lower().replace("đ", "d")
    s = "".join(
        c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn"
    )
    s = re.sub(r"[^a-z0-9]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    for prefix in ("tp ", "tinh ", "thanh pho ", "thi xa ", "thi tran "):
        if s.startswith(prefix):
            s = s[len(prefix):]
    return s


class ProvinceIndex:
    """Tra mã địa phương từ mã, tên hoặc tên viết tắt; có gợi ý mờ."""

    def __init__(self, provinces: pd.DataFrame):
        self.name_by_code: dict[str, str] = {}
        self.code_by_key: dict[str, str] = {}
        for row in provinces.itertuples(index=False):
            code = str(row.geo_code).strip().zfill(2)
            name = str(row.geo_name).strip()
            self.name_by_code[code] = name
            aliases = str(getattr(row, "aliases", "") or "").split("|")
            for raw in [code, code.lstrip("0"), name, *aliases]:
                key = norm_name(raw)
                if key:
                    self.code_by_key.setdefault(key, code)

    def resolve(self, value, fuzzy: float = 0.85):
        """Trả (mã, cách khớp, điểm) — mã None nếu không khớp."""
        raw = str(value).strip()
        if not raw:
            return None, "empty", 0.0
        key = norm_name(raw)
        if key in self.code_by_key:
            return self.code_by_key[key], "exact", 1.0
        if re.fullmatch(r"\d{1,3}", raw):
            code = raw.zfill(2)
            if code in self.name_by_code:
                return code, "code", 1.0
        best_code, best_score = None, 0.0
        for candidate, code in self.code_by_key.items():
            score = difflib.SequenceMatcher(None, key, candidate).ratio()
            if score > best_score:
                best_code, best_score = code, score
        if best_code and best_score >= fuzzy:
            return best_code, "fuzzy", round(best_score, 3)
        return None, "unresolved", round(best_score, 3)

    def suggest(self, value):
        code, method, score = self.resolve(value, fuzzy=1.01)
        if code:
            return self.name_by_code[code], score
        return None, score


def read_csv_bytes(data: bytes) -> pd.DataFrame:
    """Đọc CSV thành chuỗi thô, giữ nguyên giá trị để kiểm tra riêng tư."""
    try:
        return pd.read_csv(
            io.BytesIO(data), dtype=str, keep_default_na=False, encoding="utf-8-sig"
        )
    except UnicodeDecodeError:
        return pd.read_csv(
            io.BytesIO(data), dtype=str, keep_default_na=False, encoding="utf-8"
        )


def guess_mapping(df: pd.DataFrame) -> dict:
    """Đoán cột theo từ điển đồng nghĩa; trả None cho cột thiếu."""
    mapping: dict[str, str | None] = {}
    used: set[str] = set()
    for canon in CANON:
        names = {norm_key(x) for x in SYNONYMS[canon]}
        pick = None
        for col in df.columns:
            if col not in used and norm_key(col) in names:
                pick = col
                break
        mapping[canon] = pick
        if pick:
            used.add(pick)
    return mapping


def parse_period(value):
    match = re.search(r"(\d{4})", str(value))
    return int(match.group(1)) if match else None


def parse_value(value):
    s = str(value).strip().replace("%", "").replace(" ", "")
    if not s:
        return None
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


@dataclass
class Loaded:
    source: str
    df: pd.DataFrame
    unmapped: list[dict] = field(default_factory=list)
    fuzzy_rows: list[dict] = field(default_factory=list)
    skipped: list[dict] = field(default_factory=list)
    units: list[str] = field(default_factory=list)


def load_source(
    raw: pd.DataFrame, mapping: dict, source: str, index: ProvinceIndex,
    fuzzy: float = 0.85,
) -> Loaded:
    geo_col = mapping.get("geo")
    if not geo_col or geo_col not in raw.columns:
        raise ValueError(f"Bảng {source}: chưa chọn cột địa phương")

    rows: list[dict] = []
    unmapped: list[dict] = []
    fuzzy_rows: list[dict] = []
    skipped: list[dict] = []

    for pos, row in raw.iterrows():
        row_no = int(pos) + 2  # dòng 1 là tiêu đề
        geo_raw = str(row.get(geo_col, "")).strip()
        period = parse_period(row.get(mapping.get("period"), "")) if mapping.get("period") else None
        value = parse_value(row.get(mapping.get("value"), "")) if mapping.get("value") else None
        unit = str(row.get(mapping.get("unit"), "")).strip() if mapping.get("unit") else ""
        code, method, score = index.resolve(geo_raw, fuzzy)
        if code is None:
            unmapped.append({
                "source": source, "row_no": row_no, "geo_raw": geo_raw,
                "period": period, "value": value, "unit": unit,
            })
            continue
        if period is None or value is None:
            skipped.append({
                "source": source, "row_no": row_no, "geo_raw": geo_raw,
                "period": period, "value": value, "unit": unit,
            })
            continue
        record = {
            "source": source,
            "geo_raw": geo_raw,
            "geo_code": code,
            "geo_name": index.name_by_code[code],
            "period": period,
            "value": value,
            "unit": unit,
            "row_no": row_no,
            "raw": {c: row[c] for c in raw.columns},
        }
        rows.append(record)
        if method == "fuzzy":
            fuzzy_rows.append(
                {"source": source, "row_no": row_no, "geo_raw": geo_raw,
                 "geo_code": code, "period": period, "score": score}
            )

    df = pd.DataFrame(rows)
    units = sorted({u for u in df["unit"] if u}) if len(df) else []
    return Loaded(source=source, df=df, unmapped=unmapped,
                  fuzzy_rows=fuzzy_rows, skipped=skipped, units=units)


def evidence(loaded_row, source: str) -> dict:
    """Một hàng gốc an toàn để hiển thị/xuất: chỉ trường đã map, không cả bảng."""
    raw = loaded_row.get("raw", {})
    geo_raw = loaded_row.get("geo_raw")
    if not geo_raw:
        geo_raw = raw.get("geo_name") or raw.get("geo_code") or ""
    return {
        "Nguồn": source,
        "Dòng": int(loaded_row.get("row_no", 0)),
        "Địa phương (gốc)": str(geo_raw),
        "Kỳ": int(loaded_row.get("period") or 0),
        "Giá trị (gốc)": str(raw.get("value", loaded_row.get("value", ""))),
        "Đơn vị (gốc)": str(raw.get("unit", loaded_row.get("unit", ""))),
    }


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
