"""Bộ quy tắc phát hiện lỗi khi ghép hai bảng chỉ số SDG."""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from . import catalog, ingest, trend

DEFAULT_CONFIG = {
    "fuzzy": 0.85,
    "unit_tol": 0.15,
    "period_step": 1,
    "value_tol": 0.10,
    "trend_z": 3.5,
    "trend_min_abs": 10.0,
    "trend_min_points": 4,
}

SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


@dataclass
class Issue:
    id: str
    type: str
    severity: str
    source: str
    geo_code: str | None
    geo_name: str | None
    period: int | None
    rule: str
    explanation: str
    suggestion: str
    rows: list[dict] = field(default_factory=list)
    detail: dict = field(default_factory=dict)
    template_id: str = ""
    message_key: str = ""
    origin: str = "rules"
    ai: dict | None = None


@dataclass
class Result:
    issues: list[Issue]
    notes: list[dict]
    stats: dict
    units: dict
    uncertain: list[dict] = field(default_factory=list)


def unit_kind(unit: str):
    """Chuẩn hoá đơn vị về 'percent' hoặc 'fraction'."""
    raw = str(unit or "").strip().lower()
    if not raw:
        return None
    if "%" in raw:
        return "percent"
    key = ingest.norm_key(raw)
    if key in {"percent", "pct", "phan_tram"}:
        return "percent"
    if key in {"ti_le", "ty_le", "ratio", "fraction", "proportion", "0_1"}:
        return "fraction"
    return None


def bounds(kind: str | None):
    if kind == "percent":
        return 0.0, 100.0
    if kind == "fraction":
        return 0.0, 1.0
    return None


def expected_factor(kind_a, kind_b):
    """Giá trị A kỳ vọng gấp bao nhiêu lần giá trị B."""
    if kind_a is None or kind_b is None:
        return None
    if kind_a == kind_b:
        return 1.0
    if kind_a == "percent" and kind_b == "fraction":
        return 100.0
    if kind_a == "fraction" and kind_b == "percent":
        return 0.01
    return None


def _issue(type_, severity, source, geo, geo_name, period, rule, template_id,
           slots, rows=None, detail=None, extra="", origin="rules", ai=None) -> Issue:
    rendered = catalog.render(template_id, **slots)
    iid = f"{type_}|{source}|{geo or '-'}|{period if period is not None else '-'}|{extra}"
    return Issue(
        id=iid, type=type_, severity=severity, source=source,
        geo_code=geo, geo_name=geo_name, period=period, rule=rule,
        explanation=rendered.explanation, suggestion=rendered.suggestion,
        rows=rows or [], detail=detail or {},
        template_id=rendered.template_id, message_key=rendered.message_key,
        origin=origin, ai=ai,
    )


def _dedupe(loaded: ingest.Loaded):
    df = loaded.df.sort_values("row_no")
    dup_mask = df.duplicated(["geo_code", "period"], keep="first")
    return df[~dup_mask].copy(), df[dup_mask].copy()


def _rows_for(df: pd.DataFrame, source: str, limit: int = 20) -> list[dict]:
    return [ingest.evidence(row._asdict(), source) for row in df.head(limit).itertuples()]


def _merge_issues(issues: list[Issue]) -> list[Issue]:
    """Gộp cùng issue key (rules + AI) và giữ một hàng gốc duy nhất."""
    merged: dict[str, Issue] = {}
    for issue in issues:
        current = merged.get(issue.id)
        if current is None:
            merged[issue.id] = issue
            continue
        seen = {tuple(sorted(row.items())) for row in current.rows}
        for row in issue.rows:
            signature = tuple(sorted(row.items()))
            if signature not in seen:
                current.rows.append(row)
                seen.add(signature)
        if current.origin != issue.origin:
            current.origin = "rules+ai"
    return list(merged.values())


def _uncertain(a: ingest.Loaded, b: ingest.Loaded) -> list[dict]:
    out: list[dict] = []
    for loaded in (a, b):
        for item in loaded.unmapped:
            out.append({
                "source": loaded.source, "row_no": item["row_no"],
                "geo_raw": item["geo_raw"], "geo_code": None, "geo_name": None,
                "period": item.get("period"), "value": item.get("value"),
                "unit": item.get("unit", ""), "reason": "unmapped_geo",
            })
        for item in loaded.skipped:
            out.append({
                "source": loaded.source, "row_no": item["row_no"],
                "geo_raw": item["geo_raw"], "geo_code": None, "geo_name": None,
                "period": item.get("period"), "value": item.get("value"),
                "unit": item.get("unit", ""), "reason": "unparsed_row",
            })
        for row in loaded.df.itertuples():
            if unit_kind(row.unit) is None:
                out.append({
                    "source": loaded.source, "row_no": int(row.row_no),
                    "geo_raw": row.geo_raw, "geo_code": row.geo_code,
                    "geo_name": row.geo_name, "period": int(row.period),
                    "value": float(row.value), "unit": row.unit,
                    "reason": "unknown_unit",
                })
    # Giới hạn payload gửi AI; giữ thứ tự ổn định.
    return out[:100]


def detect(raw_a: pd.DataFrame, mapping_a: dict, raw_b: pd.DataFrame,
           mapping_b: dict, provinces: pd.DataFrame, config: dict | None = None) -> Result:
    cfg = {**DEFAULT_CONFIG, **(config or {})}
    index = ingest.ProvinceIndex(provinces)
    a = ingest.load_source(raw_a, mapping_a, "A", index, cfg["fuzzy"])
    b = ingest.load_source(raw_b, mapping_b, "B", index, cfg["fuzzy"])
    a_kept, a_dups = _dedupe(a)
    b_kept, b_dups = _dedupe(b)
    issues: list[Issue] = []

    # --- R3: tên địa phương không khớp ---
    for loaded in (a, b):
        groups: dict[str, list[dict]] = {}
        for item in loaded.unmapped:
            groups.setdefault(ingest.norm_name(item["geo_raw"]), []).append(item)
        for key, items in groups.items():
            name = items[0]["geo_raw"]
            hint, score = index.suggest(name)
            rows = [{"Nguồn": loaded.source, "Dòng": it["row_no"],
                     "Địa phương (gốc)": it["geo_raw"], "Kỳ": "",
                     "Giá trị (gốc)": "", "Đơn vị (gốc)": ""} for it in items]
            suggestion = (
                f"Khớp tay với '{hint}' (độ giống {score:.0%}) rồi chạy lại."
                if hint else "Bổ sung địa phương vào provinces.csv hoặc sửa tên trong bảng."
            )
            issues.append(_issue(
                "key_mismatch", "high", loaded.source, None, None, None, "R3",
                "key_mismatch_unmapped",
                {"name": name, "count": len(items)},
                rows, {"geo_raw": name, "score": score},
                extra=key,
            ))

    # Tên khớp mờ: vẫn ghép được nhưng phải cảnh báo để người duyệt xác nhận.
    for loaded in (a, b):
        for item in loaded.fuzzy_rows:
            row_df = loaded.df[loaded.df.row_no == item["row_no"]]
            issues.append(_issue(
                "key_mismatch", "medium", loaded.source, item["geo_code"],
                index.name_by_code[item["geo_code"]], item["period"], "R3",
                "key_mismatch_fuzzy",
                {"geo_raw": item["geo_raw"],
                 "geo_name": index.name_by_code[item["geo_code"]],
                 "score_pct": catalog.fmt_pct(item["score"])},
                _rows_for(row_df, loaded.source),
                {"geo_raw": item["geo_raw"], "score": item["score"]},
            ))

    # --- R4: trùng khoá trong cùng một nguồn ---
    for kept, dups, source in ((a_kept, a_dups, "A"), (b_kept, b_dups, "B")):
        for (geo, period), group in dups.groupby(["geo_code", "period"]):
            origin = kept[(kept.geo_code == geo) & (kept.period == period)]
            rows = _rows_for(pd.concat([origin, group]), source)
            first_row = int(origin.iloc[0].row_no)
            issues.append(_issue(
                "duplicate_key", "medium", source, geo,
                index.name_by_code[geo], int(period), "R4",
                "duplicate_key",
                {"geo_code": geo, "period": int(period),
                 "copies": len(group) + 1, "first_row": first_row},
                rows, {"copies": len(group) + 1},
            ))

    # --- R2: lệch đơn vị ---
    units_a = a_kept.unit.mode().iloc[0] if len(a_kept) else ""
    units_b = b_kept.unit.mode().iloc[0] if len(b_kept) else ""
    kind_a, kind_b = unit_kind(units_a), unit_kind(units_b)
    factor = expected_factor(kind_a, kind_b)
    if kind_a is None or kind_b is None:
        issues.append(_issue(
            "unit_mismatch", "medium", "AB", None, None, None, "R2",
            "unit_mismatch_unknown",
            {"unit_a": units_a, "unit_b": units_b},
            _rows_for(a_kept, "A", 2) + _rows_for(b_kept, "B", 2),
            {"unit_a": units_a, "unit_b": units_b},
        ))
    elif factor is not None and kind_a != kind_b:
        issues.append(_issue(
            "unit_mismatch", "high", "AB", None, None, None, "R2",
            "unit_mismatch_table",
            {"unit_a": units_a, "unit_b": units_b,
             "factor": catalog.fmt_num(factor)},
            _rows_for(a_kept, "A", 3) + _rows_for(b_kept, "B", 3),
            {"unit_a": units_a, "unit_b": units_b, "factor": factor},
        ))

    joined = a_kept.merge(b_kept, on=["geo_code", "period"], suffixes=("_a", "_b"))
    flagged_geos: set[str] = set()

    # R2b: một dòng có giá trị vượt miền của nhãn đơn vị (fraction > 1).
    row_hits: dict[str, list[tuple[str, object]]] = {}
    for loaded in (a_kept, b_kept):
        for row in loaded.itertuples():
            if unit_kind(row.unit) == "fraction" and abs(row.value) > 1.0 + 1e-9:
                row_hits.setdefault(row.geo_code, []).append((loaded.source, row))
    for geo, hits in sorted(row_hits.items()):
        source, row = hits[0]
        flagged_geos.add(geo)
        rows = _rows_for(a_kept[a_kept.geo_code == geo], "A", 3)
        rows += _rows_for(b_kept[b_kept.geo_code == geo], "B", 3)
        issues.append(_issue(
            "unit_mismatch", "high", "AB", geo, index.name_by_code[geo], None,
            "R2", "unit_mismatch_geo_row",
            {"geo_name": index.name_by_code[geo],
             "value": catalog.fmt_num(row.value), "unit": row.unit},
            rows, {"value": row.value, "unit": row.unit, "rows": len(hits)},
        ))

    # R2 mức địa phương: so trung vị A/B với hệ số kỳ vọng.
    if factor is not None and len(joined):
        for geo, group in joined.groupby("geo_code"):
            if geo in flagged_geos or len(group) < 2:
                continue
            median_a = float(group.value_a.median())
            median_b = float(group.value_b.median())
            if median_b == 0:
                continue
            ratio = median_a / median_b
            if abs(ratio / factor - 1) > cfg["unit_tol"]:
                flagged_geos.add(geo)
                rows = _rows_for(a_kept[a_kept.geo_code == geo], "A", 4)
                rows += _rows_for(b_kept[b_kept.geo_code == geo], "B", 4)
                issues.append(_issue(
                    "unit_mismatch", "high", "AB", geo, index.name_by_code[geo], None,
                    "R2", "unit_mismatch_geo_ratio",
                    {"geo_name": index.name_by_code[geo],
                     "ratio": catalog.fmt_num(ratio),
                     "factor": catalog.fmt_num(factor)},
                    rows, {"ratio": round(ratio, 4), "expected": factor},
                ))

    # --- R5: giá trị vô lý (bỏ qua địa phương đã bị nghi lệch đơn vị) ---
    implausible_geos: set[str] = set()
    for loaded, kind, source in ((a_kept, kind_a, "A"), (b_kept, kind_b, "B")):
        bnd = bounds(kind)
        if bnd is None:
            continue
        lo, hi = bnd
        for row in loaded.itertuples():
            if row.geo_code in flagged_geos:
                continue
            if lo <= row.value <= hi:
                continue
            implausible_geos.add(row.geo_code)
            issues.append(_issue(
                "implausible_value", "high", source, row.geo_code,
                index.name_by_code[row.geo_code], int(row.period), "R5",
                "implausible_value",
                {"value": catalog.fmt_num(row.value), "lo": catalog.fmt_num(lo),
                 "hi": catalog.fmt_num(hi), "unit": row.unit},
                [ingest.evidence(row._asdict(), source)],
                {"value": row.value, "bounds": [lo, hi]},
            ))

    # --- R9: lệch giá trị giữa hai nguồn cùng đơn vị (revision/mismatch) ---
    mismatch_geos: set[str] = set()
    if (kind_a is not None and kind_a == kind_b and factor == 1.0
            and len(joined)):
        for item in trend.cross_source_flags(
            joined, factor, cfg["value_tol"], flagged_geos | implausible_geos
        ):
            geo = item["geo_code"]
            mismatch_geos.add(geo)
            issues.append(_issue(
                "value_mismatch", "high", "AB", geo, index.name_by_code[geo],
                item["period"], "R9", "value_mismatch",
                {"geo_name": index.name_by_code[geo],
                 "period": item["period"],
                 "value_a": catalog.fmt_num(item["value_a"]),
                 "value_b": catalog.fmt_num(item["value_b"]),
                 "expected_a": catalog.fmt_num(item["expected_a"]),
                 "diff_pct": catalog.fmt_pct(item["diff"]),
                 "tol_pct": catalog.fmt_pct(cfg["value_tol"])},
                _rows_for(a_kept[(a_kept.geo_code == geo)
                                 & (a_kept.period == item["period"])], "A")
                + _rows_for(b_kept[(b_kept.geo_code == geo)
                                   & (b_kept.period == item["period"])], "B"),
                {"diff": round(item["diff"], 4),
                 "expected_a": round(item["expected_a"], 4)},
            ))

    # --- R8: lệch xu hướng trong từng nguồn (chỉ khi hai nguồn cùng đơn vị) ---
    if kind_a is not None and kind_a == kind_b:
        min_abs = 10.0 if kind_a == "percent" else 0.10
        skip = flagged_geos | implausible_geos | mismatch_geos
        for frame, source in ((a_kept, "A"), (b_kept, "B")):
            for geo in sorted(set(frame.geo_code)):
                if geo in skip:
                    continue
                points = []
                seen: set[int] = set()
                for row in frame[frame.geo_code == geo].itertuples():
                    period = int(row.period)
                    if period in seen:
                        continue
                    seen.add(period)
                    points.append((period, float(row.value)))
                for item in trend.robust_flags(
                    points, cfg["trend_min_points"], cfg["trend_z"], min_abs
                ):
                    issues.append(_issue(
                        "trend_deviation", "high", source, geo,
                        index.name_by_code[geo], item["period"], "R8",
                        "trend_deviation",
                        {"geo_name": index.name_by_code[geo],
                         "period": item["period"],
                         "value": catalog.fmt_num(item["value"]),
                         "expected": catalog.fmt_num(item["expected"]),
                         "residual": catalog.fmt_num(item["residual"])},
                        _rows_for(frame[(frame.geo_code == geo)
                                        & (frame.period == item["period"])],
                                  source),
                        {"residual": round(item["residual"], 4),
                         "z": round(item["z"], 2)},
                    ))

    # --- R1: thiếu kỳ bên trong khoảng đã quan sát của từng nguồn ---
    a_geos, b_geos = set(a_kept.geo_code), set(b_kept.geo_code)
    common = sorted(a_geos & b_geos)
    for source, own, other in (("A", a_kept, b_kept), ("B", b_kept, a_kept)):
        for geo in common:
            own_geo = own[own.geo_code == geo]
            if own_geo.empty:
                continue
            periods = sorted(int(p) for p in own_geo.period)
            expected = set(range(min(periods), max(periods) + 1, cfg["period_step"]))
            for period in sorted(expected - set(periods)):
                evidence = other[(other.geo_code == geo) & (other.period == period)]
                if evidence.empty:
                    continue  # cả hai nguồn cùng thiếu: không đủ căn cứ để quy lỗi
                counterpart = "B" if source == "A" else "A"
                issues.append(_issue(
                    "missing_period", "medium", source, geo,
                    index.name_by_code[geo], int(period), "R1",
                    "missing_period",
                    {"source": source, "period": int(period),
                     "geo_name": index.name_by_code[geo],
                     "counterpart": counterpart},
                    _rows_for(evidence, counterpart),
                    {"counterpart": counterpart},
                ))

    # --- R3: địa phương chỉ có ở một nguồn ---
    for source, geos, df, other_source in (("A", a_geos - b_geos, a_kept, "B"),
                                           ("B", b_geos - a_geos, b_kept, "A")):
        for geo in sorted(geos):
            rows = _rows_for(df[df.geo_code == geo], source)
            count = len(df[df.geo_code == geo])
            issues.append(_issue(
                "key_mismatch", "high", source, geo, index.name_by_code[geo], None,
                "R3", "key_mismatch_one_sided",
                {"geo_name": index.name_by_code[geo], "geo_code": geo,
                 "count": count, "source": source, "other_source": other_source},
                rows, {"present_in": source},
            ))

    # --- Ghi chú độ phủ: không tính là lỗi, dùng cho tiêu chí an toàn ---
    notes: list[dict] = []
    for geo in sorted(a_geos):
        name = index.name_by_code[geo]
        own = a_kept[a_kept.geo_code == geo]
        if geo not in b_geos:
            notes.append({"geo_code": geo, "geo_name": name,
                          "a_periods": len(own), "b_periods": 0,
                          "note": "Không có dữ liệu ở nguồn B"})
            continue
        overlap = len(set(own.period) & set(b_kept[b_kept.geo_code == geo].period))
        if overlap < 0.5 * len(own):
            notes.append({"geo_code": geo, "geo_name": name,
                          "a_periods": len(own), "b_periods": overlap,
                          "note": f"Chỉ ghép được {overlap}/{len(own)} kỳ"})

    issues = _merge_issues(issues)
    issues.sort(key=lambda i: (SEVERITY_ORDER.get(i.severity, 9), i.rule, i.id))
    stats = {
        "rows_a": len(a_kept), "rows_b": len(b_kept),
        "provinces_a": len(a_geos), "provinces_b": len(b_geos),
        "joined_pairs": len(joined), "common_provinces": len(common),
        "absent_geos": sorted(a_geos - b_geos),
        "only_b_geos": sorted(b_geos - a_geos),
        "geo_b_periods": {g: int(n) for g, n in
                          b_kept.groupby("geo_code").period.nunique().items()},
        "geo_names": dict(index.name_by_code),
        "flagged_geos": sorted(flagged_geos),
    }
    return Result(issues=issues, notes=notes, stats=stats,
                  units={"unit_a": units_a, "unit_b": units_b,
                         "kind_a": kind_a, "kind_b": kind_b, "factor": factor},
                  uncertain=_uncertain(a, b))
