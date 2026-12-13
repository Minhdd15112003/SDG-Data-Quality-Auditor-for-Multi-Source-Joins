"""Ghép hai bảng đã chuẩn hóa bằng outer join, không làm nhân dòng."""

from __future__ import annotations

import pandas as pd

KEY_COLUMNS = ["iso3", "year", "indicator", "dimensions"]


def joinable(df: pd.DataFrame) -> pd.DataFrame:
    mask = df["iso3"].notna() & (df["iso3"] != "") & df["year"].notna()
    return df.loc[mask].copy()


def deduplicate(df: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Giữ một dòng cho mỗi khóa; trả về (bảng đã lọc, số dòng bị bỏ)."""
    ordered = df.sort_values(["source_row"], kind="stable")
    deduped = ordered.drop_duplicates(subset=KEY_COLUMNS, keep="first")
    return deduped, int(len(ordered) - len(deduped))


def outer_join(a: pd.DataFrame, b: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    a_join = joinable(a)
    b_join = joinable(b)
    a_dedup, dup_a = deduplicate(a_join)
    b_dedup, dup_b = deduplicate(b_join)

    merged = pd.merge(
        a_dedup,
        b_dedup,
        on=KEY_COLUMNS,
        how="outer",
        suffixes=("_a", "_b"),
        indicator="presence",
    )
    merged["presence"] = merged["presence"].map({
        "both": "both",
        "left_only": "a_only",
        "right_only": "b_only",
    })
    merged["diff"] = (merged["value_a"] - merged["value_b"]).abs()
    merged["ratio"] = merged.apply(
        lambda r: (r["value_a"] / r["value_b"]) if pd.notna(r["value_a"]) and pd.notna(r["value_b"]) and r["value_b"] != 0 else None,
        axis=1,
    )

    both = int((merged["presence"] == "both").sum())
    only_a = int((merged["presence"] == "a_only").sum())
    only_b = int((merged["presence"] == "b_only").sum())
    stats = {
        "rows_a": int(len(a)),
        "rows_b": int(len(b)),
        "joinable_a": int(len(a_join)),
        "joinable_b": int(len(b_join)),
        "duplicates_removed_a": dup_a,
        "duplicates_removed_b": dup_b,
        "outer_rows": int(len(merged)),
        "both": both,
        "only_a": only_a,
        "only_b": only_b,
        "inner_rows": both,
        "inner_loss_a": int(len(a_join) - both),
        "inner_loss_b": int(len(b_join) - both),
        "inner_loss_total": int((len(a_join) - both) + (len(b_join) - both)),
        "unmapped_a": int(a["iso3"].isna().sum() + (a["iso3"] == "").sum()),
        "unmapped_b": int(b["iso3"].isna().sum() + (b["iso3"] == "").sum()),
        "invalid_a": int(a["year"].isna().sum()),
        "invalid_b": int(b["year"].isna().sum()),
    }
    return merged, stats
