"""Đọc CSV, ánh xạ cột và nạp cặp dữ liệu mẫu."""

from __future__ import annotations

import hashlib
import io
import json
import re
from pathlib import Path

import pandas as pd
import yaml

from src.normalize import RAW_COLUMNS, UNIT_UNKNOWN
from src.privacy import assert_safe

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config" / "sources.yaml"
MANIFEST_PATH = ROOT / "data" / "raw" / "manifest.json"
SAMPLES_MANIFEST_PATH = ROOT / "data" / "samples" / "manifest.json"
MAX_FILE_MB = 20

ROLES = ["entity_code", "entity_name", "year", "value", "indicator", "dimensions", "unit"]
# Vai trò cốt lõi để ghép/so sánh, nhưng KHÔNG bắt buộc file CSV phải có đủ:
# thiếu vai trò nào sẽ được ghi nhận để phát hiện cảnh báo mức bảng/cột.
CORE_ROLES = ["entity_code", "year", "value"]
REQUIRED_ROLES = CORE_ROLES

SYNONYMS = {
    "entity_code": ["entity_code_raw", "entity_code", "code", "iso3", "country_code", "ma", "ma_quoc_gia", "geoareacode", "countryiso3code"],
    "entity_name": ["entity_name_raw", "entity_name", "name", "country", "country_name", "ten", "ten_quoc_gia", "geoareaname"],
    "year": ["year_raw", "year", "nam", "time", "date", "period", "timeperiodstart", "thoi_gian"],
    "value": ["value_raw", "value", "gia_tri", "giatri", "val", "so_lieu", "obs_value", "giá_trị"],
    "indicator": ["indicator_raw", "indicator", "chi_tieu", "series", "indicator_code", "indicator_name"],
    "dimensions": ["dimensions_raw", "dimensions", "dimension", "phan_to", "phan_tổ"],
    "unit": ["unit_raw", "unit", "don_vi", "units", "đơn_vị"],
}


class LoadError(Exception):
    pass


class MappingError(Exception):
    def __init__(self, missing: list[str]):
        self.missing = missing
        super().__init__("Thiếu ánh xạ: " + ", ".join(missing))


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _norm_header(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(text).strip().lower()).strip("_")


def suggest_mapping(headers: list[str]) -> dict[str, str]:
    """Gợi ý ánh xạ cột bằng từ đồng nghĩa, không gọi mạng."""
    normalized = {_norm_header(h): h for h in headers}
    mapping: dict[str, str] = {}
    used: set[str] = set()
    for role in ROLES:
        for candidate in SYNONYMS[role]:
            key = _norm_header(candidate)
            if key in normalized and normalized[key] not in used:
                mapping[role] = normalized[key]
                used.add(normalized[key])
                break
    return mapping


def suggest_code_scheme(headers: list[str]) -> str:
    """Đoán kiểu mã địa phương từ tên cột; không chắc thì trả 'auto'."""
    normalized = {_norm_header(h) for h in headers}
    if normalized & {"geoareacode", "m49", "m49_code", "m49code"}:
        return "m49"
    if normalized & {"iso3", "countryiso3code", "alpha3", "alpha_3", "ma_iso3"}:
        return "iso3"
    if normalized & {"iso2", "alpha2", "alpha_2", "ma_iso2"}:
        return "iso2"
    return "auto"


def missing_roles(mapping: dict[str, str]) -> list[str]:
    return [role for role in CORE_ROLES if not mapping.get(role)]


def schema_issues_for(side: str, source_file: str, mapping: dict[str, str]) -> list[dict]:
    """Sinh mô tả thiếu vai trò để bộ phát hiện báo lỗi mức bảng/cột thay vì chặn file."""
    return [
        {"side": side, "source_file": source_file, "role": role,
         "missing": True, "confirmed": True}
        for role in missing_roles(mapping)
    ]


def detect_encoding(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "cp1252"):
        try:
            data.decode(encoding)
            return encoding
        except UnicodeDecodeError:
            continue
    raise LoadError("Không đọc được file: encoding không hợp lệ (thử UTF-8 và CP1252).")


def read_csv_bytes(data: bytes, filename: str, max_mb: int = MAX_FILE_MB) -> pd.DataFrame:
    if not data:
        raise LoadError("File rỗng.")
    if len(data) > max_mb * 1024 * 1024:
        raise LoadError(f"File quá lớn (giới hạn {max_mb} MB).")
    encoding = detect_encoding(data)
    text = data.decode(encoding)
    try:
        df = pd.read_csv(
            io.StringIO(text),
            dtype=str,
            keep_default_na=False,
            sep=None,
            engine="python",
        )
    except Exception:
        # Một số CSV một cột hoặc dấu phân cách lạ làm bộ dò tự động lỗi.
        try:
            df = pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False, sep=",")
        except Exception as exc:  # noqa: BLE001
            raise LoadError(f"Không đọc được CSV: {exc}") from exc
    if df.empty or not list(df.columns):
        raise LoadError("File rỗng hoặc không có dòng dữ liệu.")
    return df


def scan_upload(data: bytes, filename: str, max_mb: int = MAX_FILE_MB) -> tuple[pd.DataFrame, dict]:
    """Đọc file, quét riêng tư trước khi trả dữ liệu cho phần còn lại."""
    encoding = detect_encoding(data)
    df = read_csv_bytes(data, filename, max_mb)
    assert_safe(df)  # ném PrivacyError nếu có dữ liệu cá nhân
    return df, {"file": filename, "rows": len(df), "sha256": sha256_bytes(data), "encoding": encoding}


def frame_from_mapping(
    df: pd.DataFrame,
    *,
    filename: str,
    source_id: str,
    mapping: dict[str, str],
    code_scheme: str = "auto",
    indicator_default: str = "UNKNOWN",
    unit_default: str = UNIT_UNKNOWN,
) -> pd.DataFrame:
    """Ánh xạ bảng gốc sang RAW_COLUMNS.

    Không bắt buộc đủ cột: vai trò nào thiếu thì để rỗng để phần sau báo
    cảnh báo mức bảng/cột và người dùng sửa ánh xạ trên giao diện.
    """
    for role, column in mapping.items():
        if column and column not in df.columns:
            raise MappingError([f"{role}: cột '{column}' không tồn tại"])

    def col(role: str) -> pd.Series:
        name = mapping.get(role)
        if name:
            return df[name].astype(str)
        return pd.Series([""] * len(df), index=df.index)

    out = pd.DataFrame({
        "source_id": source_id,
        "source_file": filename,
        "source_row": range(2, len(df) + 2),
        "entity_code_raw": col("entity_code"),
        "entity_name_raw": col("entity_name"),
        "year_raw": col("year"),
        "indicator_raw": col("indicator").where(col("indicator") != "", indicator_default),
        "dimensions_raw": col("dimensions"),
        "value_raw": col("value"),
        "unit_raw": col("unit").where(col("unit") != "", unit_default),
    })
    return out[RAW_COLUMNS]


def load_sample_pair(
    pair_id: str, *, mapped: bool = True, manifest_path: Path = MANIFEST_PATH,
) -> dict:
    cfg = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    if pair_id not in cfg["pairs"]:
        raise LoadError(f"Không có cặp mẫu '{pair_id}'.")
    pair = cfg["pairs"][pair_id]
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    frames = {}
    meta = {"pair_id": pair_id, "label": pair["label_vi"], "indicator": pair["indicator"], "sides": {}}
    for side in ("a", "b"):
        spec = pair[side]
        key = f"{spec['source']}:{spec.get('series') or spec['indicator']}"
        info = manifest["sources"][key]
        path = ROOT / info["file"]
        df = pd.read_csv(path, dtype=str, keep_default_na=False)
        if spec["source"] == "un_sdg":
            code_scheme = "m49"
        else:
            code_scheme = "iso3"
        if mapped:
            if spec["source"] == "un_sdg":
                raw = pd.DataFrame({
                    "source_id": "A",
                    "source_file": info["file"],
                    "source_row": range(2, len(df) + 2),
                    "entity_code_raw": df["geoAreaCode"],
                    "entity_name_raw": df["geoAreaName"],
                    "year_raw": df["year"],
                    "indicator_raw": pair["indicator"],
                    "dimensions_raw": "",
                    "value_raw": df["value"],
                    "unit_raw": df["unit"],
                })
            else:
                raw = pd.DataFrame({
                    "source_id": "B",
                    "source_file": info["file"],
                    "source_row": range(2, len(df) + 2),
                    "entity_code_raw": df["countryiso3code"],
                    "entity_name_raw": df["country_name"],
                    "year_raw": df["year"],
                    "indicator_raw": pair["indicator"],
                    "dimensions_raw": "",
                    "value_raw": df["value"],
                    "unit_raw": df["unit"],
                })
            frames[side] = raw[RAW_COLUMNS]
        else:
            frames[side] = df
        meta["sides"][side] = {
            "source": spec["source"],
            "key": key,
            "file": info["file"],
            "sha256": info["sha256"],
            "rows": info["rows"],
            "unit": info["unit"],
            "code_scheme": code_scheme,
        }
    return {"pair": pair, "a": frames["a"], "b": frames["b"], "meta": meta}
