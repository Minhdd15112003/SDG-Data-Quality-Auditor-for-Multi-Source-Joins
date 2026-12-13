"""Tạo bản sao bị tiêm lỗi từ cặp 1, kèm ground truth.

Bộ phát hiện KHÔNG được import module này.
"""

from __future__ import annotations

import random
from pathlib import Path

import pandas as pd

ERROR_GROUPS = {
    "missing_year": "period",
    "multiply_100": "unit",
    "divide_100": "unit",
    "multiply_1000": "unit",
    "divide_1000": "unit",
    "percent_to_rate": "unit",
    "wrong_code": "key",
    "swap_codes": "key",
    "duplicate_exact": "duplicate",
    "duplicate_diff": "duplicate",
    "renamed_column": "schema",
    "leading_zero": "format",
}

TRAP_TYPES = ["trap_low_percent", "trap_real_spike", "trap_rounding"]


def _eligible(df: pd.DataFrame) -> pd.DataFrame:
    return df[
        df["iso3"].notna() & (df["iso3"] != "") & df["year"].notna() & df["value"].notna()
    ].copy()


def _pick(
    df: pd.DataFrame,
    count: int,
    rng: random.Random,
    used: set[int],
    *,
    third_map: dict[str, str] | None = None,
    predicate=None,
) -> list[int]:
    candidates = [
        idx for idx in df.index
        if idx not in used
        and pd.notna(df.loc[idx, "value"])
        and (predicate is None or predicate(df.loc[idx]))
    ]
    if count <= 0 or not candidates:
        return []
    if third_map:
        by_third = {g: [] for g in ("top", "mid", "bottom")}
        for idx in candidates:
            group = third_map.get(df.loc[idx, "iso3"])
            if group in by_third:
                by_third[group].append(idx)
        picked: list[int] = []
        leftovers: list[int] = []
        per = max(1, count // 3)
        for group in ("top", "mid", "bottom"):
            subset = by_third[group]
            rng.shuffle(subset)
            picked.extend(subset[:per])
            leftovers.extend(subset[per:])
        rng.shuffle(leftovers)
        picked.extend(leftovers[: max(0, count - len(picked))])
        picked = picked[:count]
    else:
        rng.shuffle(candidates)
        picked = candidates[:count]
    used.update(picked)
    return picked


def _gt(table: str, file_name: str, row: pd.Series, group: str, error_type: str,
        old_value, new_value, iso3_after=None, original_iso3=None) -> dict:
    return {
        "table": table,
        "source_file": file_name,
        "source_row": int(row["source_row"]),
        "iso3": iso3_after if iso3_after is not None else row.get("iso3"),
        "original_iso3": original_iso3 if original_iso3 is not None else row.get("iso3"),
        "entity_name": row.get("entity_name_raw"),
        "year": int(row["year"]) if pd.notna(row["year"]) else None,
        "error_group": group,
        "error_type": error_type,
        "old_value": old_value,
        "new_value": new_value,
    }


def _scale(df: pd.DataFrame, idx: int, factor: float) -> float:
    old = float(df.at[idx, "value"])
    df.at[idx, "value"] = old * factor
    return old


def inject_pair(
    clean_a: pd.DataFrame,
    clean_b: pd.DataFrame,
    seed: int,
    *,
    errors_per_type: int = 6,
    third_map: dict[str, str] | None = None,
    year_start: int | None = None,
    year_end: int | None = None,
) -> dict:
    rng = random.Random(seed)
    a = clean_a.copy().reset_index(drop=True)
    b = clean_b.copy().reset_index(drop=True)
    used_a: set[int] = set()
    used_b: set[int] = set()
    used_keys: set[tuple] = set()
    gt: list[dict] = []

    def _keys(df: pd.DataFrame) -> set[tuple]:
        return {
            (row["iso3"], int(row["year"]))
            for _, row in df.iterrows()
            if pd.notna(row.get("iso3")) and str(row.get("iso3")) != ""
            and pd.notna(row.get("year")) and pd.notna(row.get("value"))
        }

    shared_keys = _keys(a) & _keys(b)

    def used_for(table: str) -> set[int]:
        return used_a if table == "A" else used_b

    def in_scope(row: pd.Series) -> bool:
        # Chỉ tiêm trong khoảng năm được đánh giá, nếu không recall bị giảm oan.
        if pd.isna(row.get("iso3")) or str(row.get("iso3")) == "":
            return False
        if pd.isna(row.get("year")):
            return False
        if year_start is not None and int(row["year"]) < year_start:
            return False
        if year_end is not None and int(row["year"]) > year_end:
            return False
        return True

    def pick(table: str, count: int, predicate=None) -> list[int]:
        df = a if table == "A" else b

        def scoped(row):
            return in_scope(row) and (predicate is None or predicate(row))

        return _pick(df, count, rng, used_for(table), third_map=third_map, predicate=scoped)

    # 1) Thiếu năm: chỉ xóa khi địa phương còn ít nhất một năm khác trong cùng bảng.
    for table, df in (("A", a), ("B", b)):
        remaining = df.groupby("iso3")["year"].nunique().to_dict()

        def has_other_year(row):
            return (remaining.get(row["iso3"], 0) > 1
                    and (row["iso3"], int(row["year"])) in shared_keys)

        for idx in pick(table, errors_per_type, has_other_year):
            if idx not in df.index:
                continue
            row = df.loc[idx]
            if remaining.get(row["iso3"], 0) <= 1:
                continue
            remaining[row["iso3"]] -= 1
            used_keys.add((row["iso3"], int(row["year"])))
            gt.append(_gt(table, f"{table}.csv", row, "period", "missing_year", row["value"], ""))
            df = df.drop(index=idx)
        if table == "A":
            a = df
        else:
            b = df

    # 2) Lỗi đơn vị.
    unit_specs = [
        ("multiply_100", 100.0, "A"),
        ("divide_100", 1 / 100, "B"),
        ("multiply_1000", 1000.0, "A"),
        ("divide_1000", 1 / 1000, "B"),
        ("percent_to_rate", 0.01, "A"),
    ]
    for etype, factor, table in unit_specs:
        df = a if table == "A" else b
        def predicate(row, etype=etype):
            if (row["iso3"], int(row["year"])) not in shared_keys:
                return False
            if float(row["value"]) <= 0:
                return False
            return etype != "percent_to_rate" or str(row.get("unit")) == "PERCENT"
        for idx in pick(table, errors_per_type, predicate):
            row = df.loc[idx].copy()
            _scale(df, idx, factor)
            used_keys.add((row["iso3"], int(row["year"])))
            gt.append(_gt(table, f"{table}.csv", row, "unit", etype, row["value"], df.at[idx, "value"]))

    # 3) Mã sai (không ánh xạ được).
    for table, df in (("A", a), ("B", b)):
        bad = "999" if table == "A" else "ZZZ"
        for idx in pick(table, errors_per_type):
            row = df.loc[idx].copy()
            df.at[idx, "entity_code_raw"] = bad
            df.at[idx, "iso3"] = None
            used_keys.add((row["iso3"], int(row["year"])))
            gt.append(_gt(table, f"{table}.csv", row, "key", "wrong_code",
                          row["entity_code_raw"], bad, iso3_after=None, original_iso3=row["iso3"]))

    # 4) Hoán đổi mã hai nước.
    for table, df in (("A", a), ("B", b)):
        used = used_for(table)
        candidate = [i for i in df.index if i not in used and in_scope(df.loc[i])]
        rng.shuffle(candidate)
        year_sets = df.groupby("iso3")["year"].apply(lambda s: {int(y) for y in s if pd.notna(y)}).to_dict()
        pairs = []
        free = set(candidate)
        need = max(1, errors_per_type // 2)
        attempts = 0
        while len(pairs) < need and len(free) >= 2 and attempts < 500:
            attempts += 1
            left, right = rng.sample(list(free), 2)
            iso_l, iso_r = df.at[left, "iso3"], df.at[right, "iso3"]
            year_l, year_r = int(df.at[left, "year"]), int(df.at[right, "year"])
            if iso_l == iso_r or year_l != year_r:
                continue
            # Tránh tạo khóa trùng giả tạo hoặc lấp lại khóa đã xóa có chủ đích.
            if year_l in year_sets.get(iso_r, set()) or year_r in year_sets.get(iso_l, set()):
                continue
            if (iso_r, year_l) in used_keys or (iso_l, year_r) in used_keys:
                continue
            pairs.append((left, right))
            free.discard(left); free.discard(right)
        for left, right in pairs:
            row_l, row_r = df.loc[left].copy(), df.loc[right].copy()
            iso_l, iso_r = row_l["iso3"], row_r["iso3"]
            df.at[left, "entity_code_raw"] = row_r["entity_code_raw"]
            df.at[right, "entity_code_raw"] = row_l["entity_code_raw"]
            df.at[left, "iso3"] = iso_r
            df.at[right, "iso3"] = iso_l
            used.update((left, right))
            used_keys.add((iso_l, int(row_l["year"])))
            used_keys.add((iso_r, int(row_r["year"])))
            gt.append(_gt(table, f"{table}.csv", row_l, "key", "swap_codes",
                          row_l["entity_code_raw"], row_r["entity_code_raw"],
                          iso3_after=iso_r, original_iso3=iso_l))
            gt.append(_gt(table, f"{table}.csv", row_r, "key", "swap_codes",
                          row_r["entity_code_raw"], row_l["entity_code_raw"],
                          iso3_after=iso_l, original_iso3=iso_r))

    # 5) Mất số 0 đầu (chỉ bảng A dùng M49 đã đệm 3 chữ số).
    for idx in pick("A", errors_per_type, lambda r: str(r["entity_code_raw"]).startswith("0")):
        row = a.loc[idx].copy()
        old = str(row["entity_code_raw"])
        a.at[idx, "entity_code_raw"] = old.lstrip("0") or "0"
        gt.append(_gt("A", "A.csv", row, "format", "leading_zero", old, a.at[idx, "entity_code_raw"]))

    # 6) Trùng khóa.
    for table, df in (("A", a), ("B", b)):
        for etype in ("duplicate_exact", "duplicate_diff"):
            for idx in pick(table, errors_per_type):
                row = df.loc[idx].copy()
                extra = row.copy()
                if etype == "duplicate_diff":
                    extra["value"] = float(row["value"]) + 1.0
                new_idx = int(df.index.max()) + 1
                df.loc[new_idx] = extra
                used_for(table).add(new_idx)
                gt.append(_gt(table, f"{table}.csv", row, "duplicate", etype,
                              row["value"], extra["value"]))
        if table == "A":
            a = df
        else:
            b = df

    # 7) Đổi tên cột value -> gia_tri (lỗi mức bảng).
    rename_table = "A" if seed % 2 == 0 else "B"
    gt.append({
        "table": rename_table,
        "source_file": f"{rename_table}.csv",
        "source_row": None,
        "iso3": None,
        "original_iso3": None,
        "entity_name": None,
        "year": None,
        "error_group": "schema",
        "error_type": "renamed_column",
        "old_value": "value",
        "new_value": "gia_tri",
    })

    # 8) Ca bẫy không phải lỗi: đặt cùng giá trị ở cả hai nguồn.
    key_to_a = {(r["iso3"], int(r["year"])): i for i, r in a.iterrows()
                if pd.notna(r["iso3"]) and pd.notna(r["year"]) and pd.notna(r["value"])}
    key_to_b = {(r["iso3"], int(r["year"])): i for i, r in b.iterrows()
                if pd.notna(r["iso3"]) and pd.notna(r["year"]) and pd.notna(r["value"])}
    shared = [k for k in key_to_a if k in key_to_b and k not in used_keys]
    rng.shuffle(shared)
    for etype in TRAP_TYPES:
        if not shared:
            break
        key = shared.pop()
        ia, ib = key_to_a[key], key_to_b[key]
        if etype == "trap_low_percent":
            a.at[ia, "value"] = 0.5
            b.at[ib, "value"] = 0.5
        elif etype == "trap_real_spike":
            base = max(float(a.at[ia, "value"]), 1.0)
            a.at[ia, "value"] = base * 2
            b.at[ib, "value"] = base * 2
        else:
            a.at[ia, "value"] = float(a.at[ia, "value"]) + 0.4

    return {
        "a": a,
        "b": b,
        "ground_truth": pd.DataFrame(gt),
        "rename_table": rename_table,
        "seed": seed,
    }


def write_injected(inj: dict, out_dir: Path) -> dict:
    """Ghi A.csv, B.csv (một bảng có thể đổi tên cột) và ground_truth.csv."""
    out_dir.mkdir(parents=True, exist_ok=True)
    columns = ["entity_code_raw", "entity_name_raw", "year", "indicator", "dimensions", "value", "unit"]
    paths = {}
    for table, key in (("A", "a"), ("B", "b")):
        df = inj[key][columns].copy()
        value_header = "gia_tri" if inj["rename_table"] == table else "value"
        df = df.rename(columns={"value": value_header})
        path = out_dir / f"{table}.csv"
        df.to_csv(path, index=False, encoding="utf-8")
        paths[table] = path
    gt_path = out_dir / "ground_truth.csv"
    inj["ground_truth"].to_csv(gt_path, index=False, encoding="utf-8")
    paths["ground_truth"] = gt_path
    return paths
