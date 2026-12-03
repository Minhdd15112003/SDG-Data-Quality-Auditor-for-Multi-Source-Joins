"""Bộ quy tắc phát hiện lỗi khi ghép hai bảng chỉ số SDG."""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from . import ingest

DEFAULT_CONFIG = {"fuzzy": 0.85, "unit_tol": 0.15, "period_step": 1}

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


@dataclass
class Result:
    issues: list[Issue]
    notes: list[dict]
    stats: dict
    units: dict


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


def _issue(type_, severity, source, geo, geo_name, period, rule, explanation,
           suggestion, rows=None, detail=None, extra="") -> Issue:
    iid = f"{type_}|{source}|{geo or '-'}|{period if period is not None else '-'}|{extra}"
    return Issue(
        id=iid, type=type_, severity=severity, source=source,
        geo_code=geo, geo_name=geo_name, period=period, rule=rule,
        explanation=explanation, suggestion=suggestion,
        rows=rows or [], detail=detail or {},
    )


def _dedupe(loaded: ingest.Loaded):
    df = loaded.df.sort_values("row_no")
    dup_mask = df.duplicated(["geo_code", "period"], keep="first")
    return df[~dup_mask].copy(), df[dup_mask].copy()


def _rows_for(df: pd.DataFrame, source: str, limit: int = 20) -> list[dict]:
    return [ingest.evidence(row._asdict(), source) for row in df.head(limit).itertuples()]


def detect(raw_a: pd.DataFrame, mapping_a: dict, raw_b: pd.DataFrame,
           mapping_b: dict, provinces: pd.DataFrame, config: dict | None = None) -> Result:
    cfg = {**DEFAULT_CONFIG, **(config or {})}
    index = ingest.ProvinceIndex(provinces)
    a = ingest.load_source(raw_a, mapping_a, "A", index, cfg["fuzzy"])
    b = ingest.load_source(raw_b, mapping_b, "B", index, cfg["fuzzy"])
    a_kept, a_dups = _dedupe(a)
    b_kept, b_dups = _dedupe(b)
    issues: list[Issue] = []

    # --- R3: tên địa phương không khớp, nhưng có thể đoán gần đúng ---
    for loaded in (a, b):
        groups: dict[str, list[dict]] = {}
        for item in loaded.unmapped:
            groups.setdefault(ingest.norm_name(item["geo_raw"]), []).append(item)
        for key, items in groups.items():
            name = items[0]["geo_raw"]
            hint, score = index.suggest(name)
            rows = [{"Nguồn": loaded.source, "Dòng": it["row_no"],
                     "Địa phương (gốc)": it["geo_raw"], "Kỳ": "", "Giá trị (gốc)": "",
                     "Đơn vị (gốc)": ""} for it in items]
            suggestion = (
                f"Khớp tay với '{hint}' (độ giống {score:.0%}) rồi chạy lại."
                if hint else "Bổ sung địa phương vào provinces.csv hoặc sửa tên trong bảng."
            )
            issues.append(_issue(
                "key_mismatch", "high", loaded.source, None, None, None, "R3",
                f"Không nhận diện được địa phương '{name}' ({len(items)} dòng).",
                suggestion, rows, {"geo_raw": name, "score": score}, extra=key,
            ))

    # Tên khớp mờ: vẫn ghép được nhưng phải cảnh báo để người duyệt xác nhận.
    for loaded in (a, b):
        for item in loaded.fuzzy_rows:
            row_df = loaded.df[loaded.df.row_no == item["row_no"]]
            issues.append(_issue(
                "key_mismatch", "medium", loaded.source, item["geo_code"],
                index.name_by_code[item["geo_code"]], item["period"], "R3",
                f"Tên '{item['geo_raw']}' không khớp chính xác, đã ghép mờ thành "
                f"'{index.name_by_code[item['geo_code']]}' (độ giống {item['score']:.0%}).",
                "Xác nhận lại tên địa phương trong nguồn gốc.",
                _rows_for(row_df, loaded.source),
                {"geo_raw": item["geo_raw"], "score": item["score"]},
            ))

    # --- R4: trùng khoá trong cùng một nguồn ---
    for kept, dups, source in ((a_kept, a_dups, "A"), (b_kept, b_dups, "B")):
        for (geo, period), group in dups.groupby(["geo_code", "period"]):
            origin = kept[(kept.geo_code == geo) & (kept.period == period)]
            rows = _rows_for(pd.concat([origin, group]), source)
            issues.append(_issue(
                "duplicate_key", "medium", source, geo,
                index.name_by_code[geo], int(period), "R4",
                f"Khoá ({geo}, {int(period)}) xuất hiện {len(group) + 1} lần; "
                f"đang dùng dòng đầu tiên (dòng {int(origin.iloc[0].row_no)}).",
                "Xác nhận bản ghi đúng; loại bỏ hoặc đánh dấu bản trùng.",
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
            f"Không nhận diện được đơn vị: A='{units_a}', B='{units_b}'.",
            "Khai báo đơn vị rõ ràng (% hoặc tỉ lệ 0–1) trước khi ghép.",
            _rows_for(a_kept, "A", 2) + _rows_for(b_kept, "B", 2),
            {"unit_a": units_a, "unit_b": units_b},
        ))
    elif factor is not None and kind_a != kind_b:
        issues.append(_issue(
            "unit_mismatch", "high", "AB", None, None, None, "R2",
            f"Đơn vị khác nhau: A='{units_a}', B='{units_b}'. "
            f"Giá trị A kỳ vọng gấp {factor:g} lần B.",
            f"Quy đổi B sang đơn vị của A (nhân {factor:g}) trước khi so sánh.",
            _rows_for(a_kept, "A", 3) + _rows_for(b_kept, "B", 3),
            {"unit_a": units_a, "unit_b": units_b, "factor": factor},
        ))

    joined = a_kept.merge(b_kept, on=["geo_code", "period"], suffixes=("_a", "_b"))
    flagged_geos: set[str] = set()
    if factor is not None and len(joined):
        for geo, group in joined.groupby("geo_code"):
            if len(group) < 2:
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
                    "R2",
                    f"Tỉ lệ giá trị A/B của {index.name_by_code[geo]} là {ratio:.3g}, "
                    f"trong khi kỳ vọng {factor:g} theo đơn vị. Có thể một nguồn "
                    f"dùng đơn vị khác cho riêng địa phương này.",
                    "Kiểm tra lại đơn vị từng dòng của địa phương trước khi quy đổi.",
                    rows, {"ratio": round(ratio, 4), "expected": factor},
                ))

    # --- R5: giá trị vô lý (bỏ qua địa phương đã bị nghi lệch đơn vị) ---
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
            issues.append(_issue(
                "implausible_value", "high", source, row.geo_code,
                index.name_by_code[row.geo_code], int(row.period), "R5",
                f"Giá trị {row.value:g} nằm ngoài khoảng [{lo:g}, {hi:g}] của đơn vị "
                f"'{row.unit}'.",
                "Đối chiếu lại số gốc; có thể nhập sai dấu thập phân hoặc sai đơn vị.",
                [ingest.evidence(row._asdict(), source)],
                {"value": row.value, "bounds": [lo, hi]},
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
                issues.append(_issue(
                    "missing_period", "medium", source, geo,
                    index.name_by_code[geo], int(period), "R1",
                    f"Nguồn {source} không có kỳ {period} cho "
                    f"{index.name_by_code[geo]}, trong khi nguồn "
                    f"{'B' if source == 'A' else 'A'} có.",
                    "Bổ sung kỳ còn thiếu hoặc đánh dấu 'không có số liệu' có kiểm soát.",
                    _rows_for(evidence, "B" if source == "A" else "A"),
                    {"counterpart": "B" if source == "A" else "A"},
                ))

    # --- R3: địa phương chỉ có ở một nguồn ---
    for source, geos, df, other_source in (("A", a_geos - b_geos, a_kept, "B"),
                                           ("B", b_geos - a_geos, b_kept, "A")):
        for geo in sorted(geos):
            rows = _rows_for(df[df.geo_code == geo], source)
            issues.append(_issue(
                "key_mismatch", "high", source, geo, index.name_by_code[geo], None, "R3",
                f"{index.name_by_code[geo]} ({geo}) có {len(df[df.geo_code == geo])} dòng "
                f"ở nguồn {source} nhưng không có dòng nào ở nguồn {other_source}.",
                f"Kiểm tra mã/tên địa phương hoặc bổ sung dữ liệu cho nguồn {other_source}.",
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
    }
    return Result(issues=issues, notes=notes, stats=stats,
                  units={"unit_a": units_a, "unit_b": units_b,
                         "kind_a": kind_a, "kind_b": kind_b, "factor": factor})
