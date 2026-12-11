"""Benchmark tiêm lỗi: ground truth là mutation, không phải nhãn AI.

Mỗi case lưu spec (seed nền + mutation), harness dựng lại trong bộ nhớ.
Generator tự kiểm bằng oracle độc lập (so bảng trước/sau mutation), **không**
dùng chính bộ quy tắc để xác nhận ground truth.
"""

from __future__ import annotations

import json
import random
from pathlib import Path

import pandas as pd

from . import ingest, rules

ROOT = Path(__file__).resolve().parent.parent
BENCH_DIR = ROOT / "benchmark"

YEARS = list(range(2015, 2023))
COLUMNS = ["geo", "period", "value", "unit"]
MAPPING = {c: c for c in COLUMNS}
UNIT_TOL = 0.10

FAMILIES = (
    "missing_period",
    "duplicate_key",
    "implausible_value",
    "unit_table",
    "unit_geo_row",
    "key_unmapped",
    "key_fuzzy",
    "value_mismatch",
    "trend_deviation",
    "clean",
)

EXPECTED_TYPES = {
    "missing_period": ["missing_period"],
    "duplicate_key": ["duplicate_key"],
    "implausible_value": ["implausible_value"],
    "unit_table": ["unit_mismatch"],
    "unit_geo_row": ["unit_mismatch"],
    "key_unmapped": ["key_mismatch"],
    "key_fuzzy": ["key_mismatch"],
    "value_mismatch": ["value_mismatch"],
    "trend_deviation": ["trend_deviation"],
    "clean": [],
}

CLEAN_VARIANTS = ("plain", "gap_both", "short_overlap", "flat")


def provinces() -> pd.DataFrame:
    return pd.read_csv(ROOT / "data" / "provinces.csv", dtype=str,
                       keep_default_na=False)


def _frame(rows: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=COLUMNS)
    df["geo"] = df["geo"].astype(str)
    df["period"] = df["period"].astype(int)
    df["value"] = df["value"].astype(float)
    df["unit"] = df["unit"].astype(str)
    return df


def _clean_rows(rng: random.Random, codes: list[str],
                years: list[int]) -> list[dict]:
    rows: list[dict] = []
    for code in codes:
        base = rng.uniform(35.0, 95.0)
        slope = rng.uniform(-1.5, 1.5)
        for year in years:
            value = base + slope * (year - years[0]) + rng.uniform(-0.4, 0.4)
            rows.append({
                "geo": code, "period": year,
                "value": round(min(99.0, max(3.0, value)), 1),
                "unit": "%",
            })
    return rows


def _base(spec: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Bảng sạch trước mutation (đã áp biến thể clean nếu có)."""
    rng = random.Random(spec["base_seed"])
    rows = _clean_rows(rng, spec["codes"], YEARS)
    a, b = _frame(rows), _frame([dict(row) for row in rows])
    if spec["family"] != "clean":
        return a, b
    variant = spec.get("clean_variant", "plain")
    geo, period = spec.get("geo"), spec.get("period")
    if variant == "gap_both":
        for df in (a, b):
            df.drop(df[(df.geo == geo) & (df.period == period)].index,
                    inplace=True)
    elif variant == "short_overlap":
        a = a[a.period.between(2018, 2020)].reset_index(drop=True)
    elif variant == "flat":
        for df in (a, b):
            df.loc[:, "value"] = 50.0
    return a, b


def build_case(spec: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Dựng lại cặp bảng từ spec. Hàm thuần, không đọc/ghi file."""
    a, b = _base(spec)
    family = spec["family"]
    geo = spec.get("geo")
    period = spec.get("period")

    if family == "clean":
        return a, b

    if family == "missing_period":
        a = a[~((a.geo == geo) & (a.period == period))].reset_index(drop=True)

    elif family == "duplicate_key":
        row = a[(a.geo == geo) & (a.period == period)].iloc[0].to_dict()
        row["value"] = round(float(row["value"]) + 0.7, 1)
        a = pd.concat([a, pd.DataFrame([row])], ignore_index=True)

    elif family == "implausible_value":
        a.loc[(a.geo == geo) & (a.period == period), "value"] = 145.0

    elif family in {"unit_table", "unit_geo_row"}:
        b["value"] = (b["value"] / 100).round(4)
        b["unit"] = "tỉ lệ"
        if family == "unit_geo_row":
            mask = b.geo == geo
            original = {int(r.period): float(r.value)
                        for r in a[a.geo == geo].itertuples()}
            b.loc[mask, "value"] = b.loc[mask, "period"].map(original)

    elif family in {"key_unmapped", "key_fuzzy"}:
        if family == "key_unmapped":
            replacement = "Khong Ton Tai"
        else:
            names = dict(zip(provinces().geo_code, provinces().geo_name))
            replacement = names[geo] + "i"
        b.loc[b.geo == geo, "geo"] = replacement

    elif family == "value_mismatch":
        idx = b[(b.geo == geo) & (b.period == period)].index
        original = float(b.loc[idx, "value"].iloc[0])
        b.loc[idx, "value"] = round(
            original * 1.2 if original * 1.2 <= 100 else original * 0.8, 1
        )

    elif family == "trend_deviation":
        delta = 18.0 if float(
            a[(a.geo == geo) & (a.period == period)].value.iloc[0]
        ) <= 75 else -18.0
        for df in (a, b):
            idx = df[(df.geo == geo) & (df.period == period)].index
            df.loc[idx, "value"] = round(
                float(df.loc[idx, "value"].iloc[0]) + delta, 1)

    else:
        raise ValueError(f"family lạ: {family}")
    return a, b


def detect_case(spec: dict) -> rules.Result:
    a, b = build_case(spec)
    return rules.detect(a, MAPPING, b, MAPPING, provinces())


def _keys(df: pd.DataFrame) -> set[tuple[str, int]]:
    return set(zip(df.geo.astype(str), df.period.astype(int)))


def _value_map(df: pd.DataFrame) -> dict[tuple[str, int], float]:
    return {(str(r.geo), int(r.period)): float(r.value) for r in df.itertuples()}


def _validate(spec: dict) -> tuple[bool, str]:
    """Oracle độc lập: so bảng trước/sau mutation, không gọi rules.detect."""
    clean_a, clean_b = _base(spec)
    a, b = build_case(spec)
    family = spec["family"]
    geo, period = spec.get("geo"), spec.get("period")

    if family == "clean":
        for df in (a, b):
            if df.duplicated(["geo", "period"]).any():
                return False, "clean có khoá trùng"
            if not df.value.between(0, 100).all():
                return False, "clean có giá trị ngoài [0,100]"
        va, vb = _value_map(a), _value_map(b)
        for key in set(va) & set(vb):
            if abs(va[key] - vb[key]) > 1e-9:
                return False, "clean lệch giá trị giữa hai nguồn"
        return True, ""

    if family == "missing_period":
        target = (geo, period)
        removed = _keys(clean_a) - _keys(a)
        if removed != {target} or target not in _keys(b):
            return False, f"missing mutation sai: {removed}"
        return True, ""

    if family == "duplicate_key":
        if len(a) != len(clean_a) + 1:
            return False, "duplicate không thêm đúng 1 dòng"
        dup = a[a.duplicated(["geo", "period"], keep=False)]
        if not ((dup.geo == geo) & (dup.period == period)).all():
            return False, "duplicate sai khoá"
        return True, ""

    if family == "implausible_value":
        changed = a[(a.geo == geo) & (a.period == period)]
        if len(changed) != 1 or float(changed.value.iloc[0]) != 145.0:
            return False, "implausible không đặt đúng 145"
        if a.value.between(0, 100).all():
            return False, "implausible vẫn nằm trong [0,100]"
        return True, ""

    if family in {"unit_table", "unit_geo_row"}:
        if not (b.unit == "tỉ lệ").all():
            return False, "unit mutation thiếu nhãn tỉ lệ"
        too_big = b[b.value > 1.0]
        if family == "unit_table":
            if len(too_big):
                return False, "unit_table còn giá trị >1"
        else:
            if set(too_big.geo) != {geo}:
                return False, "unit_geo_row sai địa phương"
            expected = _value_map(clean_a)
            for row in too_big.itertuples():
                if abs(float(row.value) - expected[(geo, int(row.period))]) > 1e-9:
                    return False, "unit_geo_row không giữ giá trị gốc"
        return True, ""

    if family in {"key_unmapped", "key_fuzzy"}:
        if set(a.geo) != set(clean_a.geo):
            return False, "key mutation đổi nhầm nguồn A"
        changed = set(b.geo) - set(clean_b.geo)
        if len(changed) != 1:
            return False, f"key mutation đổi {len(changed)} tên"
        name = changed.pop()
        index = ingest.ProvinceIndex(provinces())
        code, method, _score = index.resolve(name, 0.85)
        if family == "key_unmapped" and code is not None:
            return False, "tên 'không tồn tại' vẫn resolve được"
        if family == "key_fuzzy" and (code != geo or method != "fuzzy"):
            return False, f"tên mờ resolve thành {code}/{method}"
        return True, ""

    if family == "value_mismatch":
        va, vb = _value_map(clean_a), _value_map(b)
        diffs = [key for key in va if va[key] and
                 abs(vb[key] - va[key]) / abs(va[key]) > UNIT_TOL]
        if diffs != [(geo, period)]:
            return False, f"value_mismatch sai vị trí: {diffs}"
        return True, ""

    if family == "trend_deviation":
        if not a.equals(b):
            return False, "trend phải giống nhau ở hai nguồn"
        changed = {key for key in _value_map(clean_a)
                   if abs(_value_map(a)[key] - _value_map(clean_a)[key]) > 1e-9}
        if changed != {(geo, period)}:
            return False, f"trend đổi quá nhiều điểm: {changed}"
        history = a[(a.geo == geo) & (a.period != period)].sort_values("period")
        before = history[history.period < period].value
        after = history[history.period > period].value
        if before.empty or after.empty:
            return False, "trend thiếu điểm lân cận"
        local = (float(before.iloc[-1]) + float(after.iloc[0])) / 2
        actual = _value_map(a)[(geo, period)]
        if abs(actual - local) < 15.0:
            return False, "trend chưa đủ lệch so với nội suy cục bộ"
        return True, ""

    return False, f"family lạ: {family}"


def _make_spec(rng: random.Random, family: str, case_id: str,
               codes_all: list[str]) -> dict:
    codes = sorted(rng.sample(codes_all, 4))
    geo = rng.choice(codes)
    period = rng.choice(YEARS[1:-1])
    source = rng.choice(["A", "B"])
    spec = {
        "case_id": case_id,
        "family": family,
        "base_seed": rng.randrange(1, 1_000_000),
        "codes": codes,
        "geo": geo,
        "period": period,
        "source": source,
        "expected": EXPECTED_TYPES[family],
        "anchor_geo": geo,
        "anchor_period": period,
    }
    if family in {"unit_table", "key_unmapped"}:
        spec.update(anchor_geo=None, anchor_period=None)
    elif family == "unit_geo_row":
        spec["anchor_period"] = None
    elif family == "clean":
        spec["clean_variant"] = rng.choice(CLEAN_VARIANTS)
        if spec["clean_variant"] == "gap_both":
            spec["anchor_period"] = spec["period"] = rng.choice(YEARS[1:-1])
        else:
            spec.update(anchor_geo=None, anchor_period=None)
    return spec


def make_cases(count: int, seed: int) -> list[dict]:
    """Sinh case có kiểm chứng độc lập; lỗi sinh -> raise, không bỏ im lặng."""
    rng = random.Random(seed)
    codes_all = sorted(provinces().geo_code)
    per_family = [count // len(FAMILIES)] * len(FAMILIES)
    for i in range(count % len(FAMILIES)):
        per_family[i] += 1
    specs: list[dict] = []
    for family, how_many in zip(FAMILIES, per_family):
        for _ in range(how_many):
            case_id = f"{'dev' if seed == 2026 else 'test'}-{len(specs):04d}"
            for _attempt in range(50):
                spec = _make_spec(rng, family, case_id, codes_all)
                ok, reason = _validate(spec)
                if ok:
                    specs.append(spec)
                    break
            else:
                raise RuntimeError(
                    f"Không sinh được case hợp lệ cho {family}: {reason}")
    return specs


def write_cases(name: str, cases: list[dict]) -> Path:
    BENCH_DIR.mkdir(exist_ok=True)
    path = BENCH_DIR / f"cases_{name}.jsonl"
    path.write_text(
        "\n".join(json.dumps(c, ensure_ascii=False) for c in cases) + "\n",
        encoding="utf-8",
    )
    return path


def load_cases(name: str) -> list[dict]:
    path = BENCH_DIR / f"cases_{name}.jsonl"
    if not path.exists():
        seed = 2026 if name == "dev" else 2027
        count = 80 if name == "dev" else 200
        write_cases(name, make_cases(count, seed))
    return [json.loads(line) for line in
            path.read_text(encoding="utf-8").splitlines() if line.strip()]


def predictions_from_result(result: rules.Result) -> list[dict]:
    return [
        {"id": issue.id, "type": issue.type, "geo_code": issue.geo_code,
         "period": issue.period, "rule": issue.rule,
         "message_key": issue.message_key,
         "explanation": issue.explanation}
        for issue in result.issues
    ]


def rule_predictions(cases: list[dict]) -> dict[str, list[dict]]:
    return {
        spec["case_id"]: predictions_from_result(detect_case(spec))
        for spec in cases
    }
