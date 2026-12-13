"""Chuẩn hóa mã/tên địa phương sang ISO3."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

import pycountry

# WB dùng XKX cho Kosovo; một số nguồn dùng 383 (M49 không chính thức).
SPECIAL_ISO3 = {"XKX"}
M49_OVERRIDES = {"383": "XKX"}

NAME_ALIASES = {
    "bolivia": "BOL",
    "bolivia plurinational state of": "BOL",
    "brunei darussalam": "BRN",
    "cabo verde": "CPV",
    "cape verde": "CPV",
    "china macao special administrative region": "MAC",
    "congo dem rep": "COD",
    "congo rep": "COG",
    "cote divoire": "CIV",
    "czech republic": "CZE",
    "democratic republic of the congo": "COD",
    "egypt arab rep": "EGY",
    "gambia the": "GMB",
    "gambia": "GMB",
    "hong kong sar china": "HKG",
    "holy see": "VAT",
    "iran islamic republic of": "IRN",
    "korea dem peoples rep": "PRK",
    "korea rep": "KOR",
    "kosovo": "XKX",
    "lao peoples democratic republic": "LAO",
    "lao pdr": "LAO",
    "macao sar china": "MAC",
    "micronesia fed sts": "FSM",
    "north macedonia": "MKD",
    "russian federation": "RUS",
    "saint vincent and the grenadines": "VCT",
    "slovak republic": "SVK",
    "st vincent and the grenadines": "VCT",
    "state of palestine": "PSE",
    "st lucia": "LCA",
    "puerto rico us": "PRI",
    "syrian arab republic": "SYR",
    "tanzania": "TZA",
    "timor leste": "TLS",
    "turkiye": "TUR",
    "united republic of tanzania": "TZA",
    "venezuela": "VEN",
    "venezuela bolivarian republic of": "VEN",
    "viet nam": "VNM",
    "west bank and gaza": "PSE",
    "yemen rep": "YEM",
}


@dataclass
class CodeResult:
    iso3: str | None
    canonical: str
    scheme: str
    format_note: str | None


def _clean_text(value: object) -> str:
    return "" if value is None else str(value).strip()


def m49_to_iso3(code: object) -> str | None:
    numeric = _clean_text(code).zfill(3)
    if numeric in M49_OVERRIDES:
        return M49_OVERRIDES[numeric]
    try:
        country = pycountry.countries.get(numeric=numeric)
    except (KeyError, LookupError):
        return None
    return country.alpha_3 if country else None


def _iso3_from_alpha3(code: str) -> str | None:
    if code in SPECIAL_ISO3:
        return code
    try:
        country = pycountry.countries.get(alpha_3=code)
    except (KeyError, LookupError):
        return None
    return country.alpha_3 if country else None


def _iso3_from_alpha2(code: str) -> str | None:
    try:
        country = pycountry.countries.get(alpha_2=code)
    except (KeyError, LookupError):
        return None
    return country.alpha_3 if country else None


def normalize_code(raw: object, scheme: str = "auto") -> CodeResult:
    """Trả về ISO3, dạng chuẩn và ghi chú định dạng (nếu có)."""
    text = "" if raw is None else str(raw)
    stripped = text.strip()
    notes: list[str] = []
    if text != stripped:
        notes.append("thừa khoảng trắng")
    if not stripped:
        return CodeResult(None, "", scheme or "auto", "mã rỗng")

    chosen = (scheme or "auto").lower()
    if chosen == "auto":
        if stripped.isdigit() and len(stripped) <= 3:
            chosen = "m49"
        elif len(stripped) == 3 and stripped.isalpha():
            chosen = "iso3"
        elif len(stripped) == 2 and stripped.isalpha():
            chosen = "iso2"
        else:
            chosen = "unknown"

    if chosen == "m49":
        if not stripped.isdigit():
            return CodeResult(None, stripped, chosen, "không phải mã số M49")
        canonical = stripped.zfill(3)
        if stripped != canonical:
            notes.append("mất số 0 đầu")
        iso3 = m49_to_iso3(canonical)
    elif chosen in ("iso3", "iso"):
        canonical = stripped.upper()
        if stripped != canonical:
            notes.append("sai hoa thường")
        iso3 = _iso3_from_alpha3(canonical)
    elif chosen == "iso2":
        canonical = stripped.upper()
        if stripped != canonical:
            notes.append("sai hoa thường")
        iso3 = _iso3_from_alpha2(canonical)
    else:
        canonical = stripped
        iso3 = None

    return CodeResult(iso3, canonical, chosen, "; ".join(notes) or None)


def normalize_name_key(name: object) -> str:
    text = _clean_text(name).casefold()
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"\([^)]*\)", " ", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def iso3_from_name(name: object) -> str | None:
    text = _clean_text(name)
    if not text:
        return None
    key = normalize_name_key(text)
    if key in NAME_ALIASES:
        return NAME_ALIASES[key]
    if key.startswith("the "):
        key = key[4:]
        if key in NAME_ALIASES:
            return NAME_ALIASES[key]
    try:
        country = pycountry.countries.lookup(text)
    except LookupError:
        return None
    return country.alpha_3 if country else None
