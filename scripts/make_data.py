"""Sinh hai bảng CSV tổng hợp SDG 17.8.1 (cấp tỉnh) kèm nhãn lỗi đã cài sẵn.

Chạy: python scripts/make_data.py
Seed cố định nên dữ liệu và nhãn tái tạo được.
"""

from __future__ import annotations

import json
import random
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

HIGH = {"01", "31", "22", "48", "79", "92", "74", "75", "40", "38"}
MID = {"46", "56", "66", "64"}
LOW = {"14", "12", "04", "02"}
ABSENT_B = {"68", "89"}          # có ở A, không có ở B
B_ONLY = {"11"}                  # chỉ có ở B
PERCENT_UNIT = "%"
RATIO_UNIT = "tỉ lệ"
BASE_2023 = {
    "01": 88.5, "31": 84.2, "22": 83.1, "48": 87.4, "79": 89.3, "92": 78.6,
    "74": 86.0, "75": 82.4, "40": 74.8, "38": 73.2, "46": 76.1, "56": 75.4,
    "66": 68.9, "64": 66.5, "14": 57.2, "12": 52.8, "04": 54.1, "02": 53.6,
    "68": 72.3, "89": 70.8, "11": 71.9,
}
YEARS = range(2015, 2024)

# (loại lỗi, nguồn, mã địa phương, kỳ, ghi chú) — cũng là nguồn sinh nhãn.
ERRORS = [
    ("missing_period", "A", "40", 2016, "Thiếu kỳ 2016 ở nguồn A"),
    ("missing_period", "B", "31", 2020, "Thiếu kỳ 2020 ở nguồn B"),
    ("missing_period", "B", "22", 2021, "Thiếu kỳ 2021 ở nguồn B"),
    ("missing_period", "B", "46", 2020, "Thiếu kỳ giữa chuỗi ở nguồn B"),
    ("missing_period", "B", "12", 2020, "Tỉnh ít dữ liệu bị thiếu kỳ"),
    ("unit_mismatch", "AB", None, None, "Hai bảng khác đơn vị: % và tỉ lệ 0–1"),
    ("unit_mismatch", "B", "74", None, "Bình Dương ghi % dù cột đơn vị là tỉ lệ"),
    ("unit_mismatch", "B", "75", None, "Đồng Nai ghi % dù cột đơn vị là tỉ lệ"),
    ("duplicate_key", "A", "48", 2019, "Đà Nẵng 2019 lặp dòng ở nguồn A"),
    ("duplicate_key", "B", "92", 2020, "Cần Thơ 2020 lặp dòng ở nguồn B"),
    ("implausible_value", "A", "02", 2018, "Hà Giang 2018 = 145%"),
    ("implausible_value", "B", "14", 2020, "Sơn La 2020 = -0.03"),
    ("key_mismatch", "A", "68", None, "Lâm Đồng không có ở nguồn B"),
    ("key_mismatch", "A", "89", None, "An Giang không có ở nguồn B"),
    ("key_mismatch", "B", "11", None, "Bình Phước chỉ có ở nguồn B"),
    ("key_mismatch", "B", "01", 2021, "Hà Nội 2021 ghi 'Hanoi' ở nguồn B"),
]
ANOMALY_UNIT_GEOS = {"74", "75"}


def percent_value(code: str, year: int) -> float:
    rng = random.Random(int(code) * 10_000 + year)
    trend = BASE_2023[code] - 0.85 * (2023 - year)
    return round(min(97.5, max(20.0, trend + rng.uniform(-1.2, 1.2))), 1)


def build_clean(provinces: pd.DataFrame):
    """Hai bảng sạch (chưa cài lỗi) — dùng lại cho benchmark."""
    names = dict(zip(provinces.geo_code, provinces.geo_name))

    a_rows: list[dict] = []
    b_rows: list[dict] = []
    for code, name in names.items():
        if code in B_ONLY:
            for year in (2020, 2021):
                b_rows.append({"tinh_thanh": name, "nam": year,
                               "ty_le": round(percent_value(code, year) / 100, 4),
                               "don_vi": RATIO_UNIT})
            continue
        for year in YEARS:
            value = percent_value(code, year)
            a_rows.append({"geo_code": code, "geo_name": name,
                           "period": year, "value": value, "unit": PERCENT_UNIT})
            if code in ABSENT_B:
                continue
            if code in HIGH:
                covered = True
            elif code in MID:
                covered = 2018 <= year <= 2022
            else:
                covered = 2019 <= year <= 2021
            if not covered:
                continue
            raw = value if code in ANOMALY_UNIT_GEOS else round(value / 100, 4)
            b_rows.append({"tinh_thanh": name, "nam": year,
                           "ty_le": raw, "don_vi": RATIO_UNIT})

    return pd.DataFrame(a_rows), pd.DataFrame(b_rows)


def apply_errors(a: pd.DataFrame, b: pd.DataFrame, provinces: pd.DataFrame,
                 errors=ERRORS):
    """Cài lỗi theo đúng danh sách; ground truth chính là danh sách này."""
    names = dict(zip(provinces.geo_code, provinces.geo_name))
    for kind, source, geo, period, _note in errors:
        if kind == "missing_period":
            if source == "A":
                a = a[~((a.geo_code == geo) & (a.period == period))]
            else:
                b = b[~((b.tinh_thanh == names[geo]) & (b.nam == period))]
        elif kind == "implausible_value":
            if source == "A":
                a.loc[(a.geo_code == geo) & (a.period == period), "value"] = 145.0
            else:
                b.loc[(b.tinh_thanh == names[geo]) & (b.nam == period), "ty_le"] = -0.03
        elif kind == "duplicate_key":
            if source == "A":
                row = a[(a.geo_code == geo) & (a.period == period)].iloc[0].to_dict()
                row["value"] = round(float(row["value"]) + 0.6, 1)
                a = pd.concat([a, pd.DataFrame([row])], ignore_index=True)
            else:
                row = b[(b.tinh_thanh == names[geo]) & (b.nam == period)].iloc[0].to_dict()
                row["ty_le"] = round(float(row["ty_le"]) + 0.002, 4)
                b = pd.concat([b, pd.DataFrame([row])], ignore_index=True)
        elif kind == "key_mismatch" and source == "B" and geo == "01":
            b.loc[(b.tinh_thanh == names[geo]) & (b.nam == period), "tinh_thanh"] = "Hanoi"

    a = a.sort_values(["geo_code", "period"], kind="stable").reset_index(drop=True)
    b = b.sort_values(["tinh_thanh", "nam"], kind="stable").reset_index(drop=True)
    return a, b


def build():
    provinces = pd.read_csv(DATA / "provinces.csv", dtype=str, keep_default_na=False)
    a, b = build_clean(provinces)
    a, b = apply_errors(a, b, provinces)

    labels = [
        {"id": f"L{i + 1:02d}", "type": kind, "source": source,
         "geo": geo, "period": period, "note": note}
        for i, (kind, source, geo, period, note) in enumerate(ERRORS)
    ]
    return a, b, labels


def main():
    a, b, labels = build()
    a.to_csv(DATA / "source_a.csv", index=False, encoding="utf-8")
    b.to_csv(DATA / "source_b.csv", index=False, encoding="utf-8")
    (DATA / "labels.json").write_text(
        json.dumps(labels, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"source_a.csv: {len(a)} dòng")
    print(f"source_b.csv: {len(b)} dòng")
    print(f"labels.json: {len(labels)} nhãn")


if __name__ == "__main__":
    main()
