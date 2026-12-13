"""Bộ phát hiện lỗi dựa hoàn toàn trên quy tắc. Không đọc dữ liệu tiêm lỗi."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import yaml

from src.keys import iso3_from_name
from src.merge import KEY_COLUMNS, deduplicate, joinable, outer_join
from src.normalize import UNIT_UNKNOWN

ROOT = Path(__file__).resolve().parents[1]
RULES_PATH = ROOT / "config" / "rules.yaml"


def load_rules(path: Path = RULES_PATH) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _py(value: object) -> object:
    if isinstance(value, (pd.Timestamp,)):
        return value.isoformat()
    if hasattr(value, "item"):
        try:
            return value.item()
        except (ValueError, AttributeError):
            pass
    if isinstance(value, float) and pd.isna(value):
        return None
    if value is pd.NA:
        return None
    return value


def _alert(
    rule_id: str,
    severity: str,
    *,
    iso3: str | None = None,
    year: int | None = None,
    source_file: str | None = None,
    source_row: int | None = None,
    raw_rows: list[dict] | None = None,
    evidence: dict | None = None,
    rule_version: str,
) -> dict:
    return {
        "alert_id": "",
        "rule_id": rule_id,
        "severity": severity,
        "iso3": iso3,
        "year": int(year) if year is not None and pd.notna(year) else None,
        "source_file": source_file,
        "source_row": int(source_row) if source_row is not None and pd.notna(source_row) else None,
        "raw_rows": raw_rows or [],
        "evidence": {k: _py(v) for k, v in (evidence or {}).items()},
        "rule_version": rule_version,
    }


def _row_ref(row: pd.Series) -> dict:
    return {
        "source_id": row.get("source_id"),
        "source_file": row.get("source_file"),
        "source_row": int(row.get("source_row")),
    }


def _refs(group: pd.DataFrame) -> list[dict]:
    return [_row_ref(row) for _, row in group.iterrows()]


def finalize_alerts(alerts: list[dict], version: str) -> list[dict]:
    alerts.sort(key=lambda a: (
        a["rule_id"],
        str(a.get("iso3") or ""),
        a.get("year") or 0,
        str(a.get("source_file") or ""),
        a.get("source_row") or 0,
        json.dumps(a.get("evidence", {}), sort_keys=True, ensure_ascii=False, default=str),
    ))
    for index, alert in enumerate(alerts, start=1):
        alert["alert_id"] = f"AL-{index:05d}"
    return alerts


def _num(value: object) -> str:
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:.4g}"
    return str(value)


def _where(alert: dict) -> str:
    iso3, year = alert.get("iso3"), alert.get("year")
    if iso3 and year is not None:
        return f"địa phương {iso3}, năm {year}"
    if iso3:
        return f"địa phương {iso3}"
    if year is not None:
        return f"năm {year}"
    return "mức bảng/cột (không gắn địa phương hay năm)"


def explain_alert_rule(alert: dict, rules: dict) -> dict:
    """Sinh lý do và hướng xử lý từ chính bằng chứng của cảnh báo, không dùng AI."""
    e = alert.get("evidence") or {}
    t = rules.get("thresholds") or {}
    rule = alert.get("rule_id")
    reasons: list[str] = []
    fix = ""

    if rule == "SCHEMA_COLUMN":
        reasons.append(
            f"Nguồn {e.get('side') or '?'} không có cột được gán cho vai trò "
            f"'{e.get('role') or '?'}', hoặc người dùng chưa xác nhận ánh xạ."
        )
        if e.get("suggested_column"):
            reasons.append(
                f"Cột gần nhất theo từ đồng nghĩa là '{e['suggested_column']}' nhưng chưa được xác nhận."
            )
        fix = "Vào màn hình 2, chọn đúng cột cho vai trò này ở cả hai nguồn rồi đánh dấu xác nhận."
    elif rule == "KEY_UNMAPPED":
        reasons.append(
            f"Mã gốc '{_num(e.get('entity_code_raw'))}' (tên '{_num(e.get('entity_name_raw'))}') "
            f"không đổi được sang ISO3 theo kiểu mã '{_num(e.get('code_scheme'))}'."
        )
        fix = ("Kiểm tra kiểu mã đã chọn; sửa mã/tên về mã quốc gia hợp lệ, "
               "hoặc loại dòng tổng hợp khu vực khỏi dữ liệu.")
    elif rule == "KEY_NAME_MISMATCH":
        reasons.append(
            f"Mã '{_num(e.get('entity_code_raw'))}' cho ra {_num(e.get('code_iso3'))}, "
            f"nhưng tên '{_num(e.get('entity_name_raw'))}' lại ứng với {_num(e.get('name_iso3'))}."
        )
        fix = "Đối chiếu lại mã và tên địa phương; một trong hai trường đang bị sai."
    elif rule == "KEY_FORMAT":
        reasons.append(
            f"Mã '{_num(e.get('entity_code_raw'))}' sai định dạng chuẩn nhưng chuẩn hóa được "
            f"thành '{_num(e.get('canonical_code'))}': {_num(e.get('format_note'))}."
        )
        fix = "Không chặn ghép; nên sửa định dạng ngay ở nguồn để tránh nhầm lẫn sau này."
    elif rule == "KEY_DUPLICATE":
        kind = e.get("duplicate_kind")
        detail = ("các dòng trùng hoàn toàn về giá trị" if kind == "exact"
                  else "các dòng có cùng khóa nhưng giá trị khác nhau (mâu thuẫn)")
        reasons.append(
            f"Có {_num(e.get('row_count'))} dòng cùng khóa {alert.get('iso3')}/{alert.get('year')} "
            f"trong {alert.get('source_file')}: {detail}; giá trị: "
            f"{', '.join(_num(v) for v in (e.get('values') or []))}. "
            "Hệ thống giữ dòng đầu tiên để ghép nên các dòng còn lại không tham gia so sánh."
        )
        fix = "Xác định dòng đúng theo đơn vị/phân tổ rồi loại bỏ hoặc gộp các dòng trùng."
    elif rule == "PERIOD_MISSING_ONE":
        reasons.append(
            f"Năm {alert.get('year')} có trong nguồn {e.get('present_in')} "
            f"(dòng {alert.get('source_file')}:{alert.get('source_row')}) nhưng không có trong "
            f"nguồn {e.get('missing_in')}"
            + (f" (file {e['missing_source_file']})." if e.get("missing_source_file") else ".")
        )
        fix = ("Kiểm tra nguồn thiếu: có thể năm đó chưa được tải hoặc chỉ tiêu không được thu thập; "
               "nếu có dữ liệu, bổ sung rồi chạy lại.")
    elif rule == "PERIOD_GAP_BOTH":
        reasons.append(
            f"Hai nguồn có dữ liệu ở {e.get('prev_year')} và {e.get('next_year')}, "
            f"nhưng cả hai đều không có năm {alert.get('year')}."
        )
        fix = "Đây là khoảng trống thật của dữ liệu nguồn, không phải lỗi ghép; ghi nhận khi so sánh."
    elif rule == "UNIT_DECLARED_MISMATCH":
        reasons.append(
            f"Chỉ tiêu '{e.get('indicator')}' được khai báo đơn vị A = "
            f"{', '.join(map(str, e.get('units_a') or []))}, "
            f"B = {', '.join(map(str, e.get('units_b') or []))}."
        )
        if UNIT_UNKNOWN in (e.get("units_a") or []) or UNIT_UNKNOWN in (e.get("units_b") or []):
            reasons.append("Một bên chưa được chọn đơn vị nên không thể đối chiếu.")
        fix = ("Chọn đúng đơn vị ở màn hình 2 hoặc quy đổi hai nguồn về cùng đơn vị; "
               "các quy tắc so sánh giá trị đang bị chặn cho chỉ tiêu này.")
    elif rule == "UNIT_SCALE_SUSPECT":
        if e.get("reason") == "percent_out_of_range":
            reasons.append(
                f"Đơn vị là % nhưng giá trị A = {_num(e.get('value_a'))}, "
                f"B = {_num(e.get('value_b'))} nằm ngoài [{_num(e.get('percent_min'))}, "
                f"{_num(e.get('percent_max'))}]."
            )
        else:
            tolerance = e.get("tolerance")
            reasons.append(
                f"Giá trị A = {_num(e.get('value_a'))}, B = {_num(e.get('value_b'))}; "
                f"tỷ số A/B = {_num(e.get('ratio'))} gần đúng hệ số {_num(e.get('factor'))} "
                f"(sai khác cho phép "
                f"{f'{tolerance:.0%}' if isinstance(tolerance, (int, float)) else '—'}), "
                f"tức một nguồn đang dùng đơn vị lớn/nhỏ hơn {_num(e.get('factor'))} lần."
            )
        fix = "Xác minh đơn vị thực tế của từng nguồn và quy đổi về cùng một đơn vị trước khi so sánh."
    elif rule == "VALUE_DIFF":
        if e.get("unit") == "PERCENT":
            reasons.append(
                f"A = {_num(e.get('value_a'))}, B = {_num(e.get('value_b'))}; lệch "
                f"{_num(e.get('diff'))} điểm % vượt ngưỡng {_num(t.get('value_diff_pct_points'))} điểm %."
            )
        else:
            diff = e.get("diff")
            threshold = t.get("value_diff_relative")
            reasons.append(
                f"A = {_num(e.get('value_a'))}, B = {_num(e.get('value_b'))}; lệch tương đối "
                f"{f'{diff:.1%}' if isinstance(diff, float) else _num(diff)} vượt ngưỡng "
                f"{f'{threshold:.0%}' if isinstance(threshold, float) else _num(threshold)}."
            )
        fix = ("Kiểm tra lại bản ghi ở cả hai nguồn; nếu đơn vị đã đúng thì đây là mâu thuẫn số liệu "
               "cần đối chiếu thủ công.")
    else:
        reasons.append("Không có mô tả chi tiết cho quy tắc này.")
        fix = "Xem bằng chứng gốc và đối chiếu thủ công."

    return {
        "where": _where(alert),
        "summary": reasons[0] if reasons else "",
        "reasons": reasons,
        "fix": fix,
    }


def schema_alerts(schema_issues: list[dict] | None, rules: dict) -> list[dict]:
    alerts: list[dict] = []
    version = rules["version"]
    for issue in schema_issues or []:
        confirmed = issue.get("confirmed", False)
        roles = issue.get("missing_roles") or ([issue["role"]] if issue.get("role") else [])
        if confirmed and not issue.get("missing", False):
            continue
        for role in roles:
            alerts.append(_alert(
                "SCHEMA_COLUMN",
                rules["severities"]["SCHEMA_COLUMN"],
                source_file=issue.get("source_file"),
                evidence={
                    "side": issue.get("side"),
                    "role": role,
                    "suggested_column": issue.get("suggested_column"),
                    "confirmed": confirmed,
                    "message": "Cột bắt buộc chưa được xác nhận ánh xạ.",
                },
                rule_version=version,
            ))
    return alerts


def duplicate_alerts(df: pd.DataFrame, rules: dict) -> list[dict]:
    alerts: list[dict] = []
    version = rules["version"]
    work = joinable(df)
    for key, group in work.groupby(KEY_COLUMNS, dropna=False):
        if len(group) < 2:
            continue
        values = group["value"].tolist()
        first = values[0]
        exact = all((pd.isna(v) and pd.isna(first)) or v == first for v in values)
        iso3, year, indicator, dimensions = key
        alerts.append(_alert(
            "KEY_DUPLICATE",
            rules["severities"]["KEY_DUPLICATE"],
            iso3=iso3,
            year=year,
            source_file=group.iloc[0]["source_file"],
            source_row=group.iloc[0]["source_row"],
            raw_rows=_refs(group),
            evidence={
                "duplicate_kind": "exact" if exact else "conflicting",
                "indicator": indicator,
                "dimensions": dimensions,
                "row_count": int(len(group)),
                "values": [_py(v) for v in values],
            },
            rule_version=version,
        ))
    return alerts


def key_alerts(df: pd.DataFrame, rules: dict) -> list[dict]:
    alerts: list[dict] = []
    version = rules["version"]
    for _, row in df.iterrows():
        iso3 = row.get("iso3")
        missing_code = iso3 is None or (isinstance(iso3, float) and pd.isna(iso3)) or str(iso3).strip() == ""
        if missing_code:
            alerts.append(_alert(
                "KEY_UNMAPPED",
                rules["severities"]["KEY_UNMAPPED"],
                year=row.get("year"),
                source_file=row.get("source_file"),
                source_row=row.get("source_row"),
                raw_rows=[_row_ref(row)],
                evidence={
                    "entity_code_raw": row.get("entity_code_raw"),
                    "entity_name_raw": row.get("entity_name_raw"),
                    "code_scheme": row.get("code_scheme"),
                    "message": "Mã không ánh xạ được sang ISO3.",
                },
                rule_version=version,
            ))
            continue
        name_iso3 = iso3_from_name(row.get("entity_name_raw"))
        if name_iso3 and name_iso3 != iso3:
            alerts.append(_alert(
                "KEY_NAME_MISMATCH",
                rules["severities"]["KEY_NAME_MISMATCH"],
                iso3=iso3,
                year=row.get("year"),
                source_file=row.get("source_file"),
                source_row=row.get("source_row"),
                raw_rows=[_row_ref(row)],
                evidence={
                    "entity_code_raw": row.get("entity_code_raw"),
                    "entity_name_raw": row.get("entity_name_raw"),
                    "name_iso3": name_iso3,
                    "code_iso3": iso3,
                },
                rule_version=version,
            ))
        if row.get("format_note") and str(row.get("format_note")).strip() and str(row.get("format_note")) != "nan":
            alerts.append(_alert(
                "KEY_FORMAT",
                rules["severities"]["KEY_FORMAT"],
                iso3=iso3,
                year=row.get("year"),
                source_file=row.get("source_file"),
                source_row=row.get("source_row"),
                raw_rows=[_row_ref(row)],
                evidence={
                    "entity_code_raw": row.get("entity_code_raw"),
                    "canonical_code": row.get("canonical_code"),
                    "format_note": row.get("format_note"),
                },
                rule_version=version,
            ))
    return alerts


def _entity_years(df: pd.DataFrame, year_start: int | None, year_end: int | None) -> dict:
    work = joinable(df)
    work = work[work["value"].notna()]
    if year_start is not None:
        work = work[work["year"] >= year_start]
    if year_end is not None:
        work = work[work["year"] <= year_end]
    result: dict[tuple, dict[int, pd.Series]] = {}
    for _, row in work.sort_values("source_row").iterrows():
        key = (row["iso3"], row["indicator"], row["dimensions"])
        result.setdefault(key, {}).setdefault(int(row["year"]), row)
    return result


def period_alerts(a: pd.DataFrame, b: pd.DataFrame, rules: dict,
                  year_start: int | None, year_end: int | None) -> list[dict]:
    alerts: list[dict] = []
    version = rules["version"]
    years_a = _entity_years(a, year_start, year_end)
    years_b = _entity_years(b, year_start, year_end)
    both_entities = set(years_a) & set(years_b)
    for entity in sorted(both_entities, key=str):
        iso3, indicator, dimensions = entity
        map_a, map_b = years_a[entity], years_b[entity]
        for year in sorted(set(map_a) - set(map_b)):
            row = map_a[year]
            alerts.append(_alert(
                "PERIOD_MISSING_ONE",
                rules["severities"]["PERIOD_MISSING_ONE"],
                iso3=iso3, year=year,
                source_file=row["source_file"], source_row=row["source_row"],
                raw_rows=[_row_ref(row)],
                evidence={
                    "present_in": "A", "missing_in": "B",
                    "missing_source_file": map_b[next(iter(map_b))]["source_file"] if map_b else None,
                    "indicator": indicator, "dimensions": dimensions,
                },
                rule_version=version,
            ))
        for year in sorted(set(map_b) - set(map_a)):
            row = map_b[year]
            alerts.append(_alert(
                "PERIOD_MISSING_ONE",
                rules["severities"]["PERIOD_MISSING_ONE"],
                iso3=iso3, year=year,
                source_file=row["source_file"], source_row=row["source_row"],
                raw_rows=[_row_ref(row)],
                evidence={
                    "present_in": "B", "missing_in": "A",
                    "missing_source_file": map_a[next(iter(map_a))]["source_file"] if map_a else None,
                    "indicator": indicator, "dimensions": dimensions,
                },
                rule_version=version,
            ))
        all_years = sorted(set(map_a) | set(map_b))
        if len(all_years) >= 2:
            for prev_year, next_year in zip(all_years, all_years[1:]):
                if next_year - prev_year <= 1:
                    continue
                row = map_a.get(prev_year)
                if row is None:
                    row = map_b.get(prev_year)
                for year in range(prev_year + 1, next_year):
                    alerts.append(_alert(
                        "PERIOD_GAP_BOTH",
                        rules["severities"]["PERIOD_GAP_BOTH"],
                        iso3=iso3, year=year,
                        source_file=row["source_file"], source_row=row["source_row"],
                        raw_rows=[_row_ref(row)],
                        evidence={
                            "prev_year": prev_year, "next_year": next_year,
                            "indicator": indicator, "dimensions": dimensions,
                            "message": "Cả hai nguồn đều thiếu năm này; đây là khoảng trống thật, không phải lỗi ghép.",
                        },
                        rule_version=version,
                    ))
    return alerts


def unit_alerts(a: pd.DataFrame, b: pd.DataFrame, rules: dict) -> tuple[list[dict], set[str]]:
    alerts: list[dict] = []
    blocked: set[str] = set()
    version = rules["version"]
    units_a = {k: set(v["unit"].dropna().unique()) for k, v in a.groupby("indicator")}
    units_b = {k: set(v["unit"].dropna().unique()) for k, v in b.groupby("indicator")}
    for indicator in sorted(set(units_a) | set(units_b)):
        if indicator not in units_a or indicator not in units_b:
            continue
        set_a, set_b = units_a[indicator], units_b[indicator]
        if set_a == set_b and UNIT_UNKNOWN not in set_a:
            continue
        blocked.add(indicator)
        alerts.append(_alert(
            "UNIT_DECLARED_MISMATCH",
            rules["severities"]["UNIT_DECLARED_MISMATCH"],
            source_file=None,
            evidence={
                "indicator": indicator,
                "units_a": sorted(set_a),
                "units_b": sorted(set_b),
                "message": "Đơn vị hai nguồn khác nhau hoặc chưa được chọn; chặn so sánh.",
            },
            rule_version=version,
        ))
    return alerts, blocked


def value_alerts(merged: pd.DataFrame, rules: dict, blocked_indicators: set[str]) -> list[dict]:
    alerts: list[dict] = []
    version = rules["version"]
    thresholds = rules["thresholds"]
    factors = thresholds["scale_factors"]
    tol = thresholds["scale_rel_tolerance"]
    pmin, pmax = thresholds["percent_min"], thresholds["percent_max"]
    for _, row in merged.iterrows():
        if row["presence"] != "both":
            continue
        if row.get("indicator") in blocked_indicators:
            continue
        va, vb = row.get("value_a"), row.get("value_b")
        if pd.isna(va) or pd.isna(vb):
            continue
        unit_a, unit_b = row.get("unit_a"), row.get("unit_b")
        if not unit_a or not unit_b or unit_a != unit_b:
            continue
        refs = [
            {"source_id": row.get("source_id_a"), "source_file": row.get("source_file_a"), "source_row": int(row.get("source_row_a"))},
            {"source_id": row.get("source_id_b"), "source_file": row.get("source_file_b"), "source_row": int(row.get("source_row_b"))},
        ]
        if unit_a == "PERCENT" and not (pmin <= va <= pmax and pmin <= vb <= pmax):
            alerts.append(_alert(
                "UNIT_SCALE_SUSPECT",
                rules["severities"]["UNIT_SCALE_SUSPECT"],
                iso3=row["iso3"], year=row["year"],
                source_file=row.get("source_file_a"), source_row=row.get("source_row_a"),
                raw_rows=refs,
                evidence={
                    "reason": "percent_out_of_range",
                    "value_a": va, "value_b": vb,
                    "percent_min": pmin, "percent_max": pmax,
                },
                rule_version=version,
            ))
            continue
        scale_hit = None
        if vb != 0:
            ratio = va / vb
            for factor in factors:
                if abs(ratio - factor) / factor <= tol:
                    scale_hit = (ratio, factor)
                    break
        if scale_hit:
            alerts.append(_alert(
                "UNIT_SCALE_SUSPECT",
                rules["severities"]["UNIT_SCALE_SUSPECT"],
                iso3=row["iso3"], year=row["year"],
                source_file=row.get("source_file_a"), source_row=row.get("source_row_a"),
                raw_rows=refs,
                evidence={
                    "reason": "ratio_matches_scale",
                    "value_a": va, "value_b": vb, "ratio": scale_hit[0],
                    "factor": scale_hit[1], "tolerance": tol,
                    "unit": unit_a,
                },
                rule_version=version,
            ))
            continue
        if unit_a == "PERCENT":
            diff = abs(va - vb)
            exceeded = diff > thresholds["value_diff_pct_points"]
            threshold = thresholds["value_diff_pct_points"]
        else:
            denominator = max(abs(va), abs(vb), 1e-9)
            diff = abs(va - vb) / denominator
            exceeded = diff > thresholds["value_diff_relative"]
            threshold = thresholds["value_diff_relative"]
        if exceeded:
            alerts.append(_alert(
                "VALUE_DIFF",
                rules["severities"]["VALUE_DIFF"],
                iso3=row["iso3"], year=row["year"],
                source_file=row.get("source_file_a"), source_row=row.get("source_row_a"),
                raw_rows=refs,
                evidence={
                    "value_a": va, "value_b": vb, "diff": diff,
                    "threshold": threshold, "unit": unit_a,
                },
                rule_version=version,
            ))
    return alerts


def apply_quality_flags(merged: pd.DataFrame, alerts: list[dict]) -> pd.DataFrame:
    merged = merged.copy()
    global_severity = None
    global_rules: list[str] = []
    by_key: dict[tuple, list[dict]] = {}
    for alert in alerts:
        if alert.get("iso3") and alert.get("year") is not None:
            by_key.setdefault((alert["iso3"], alert["year"]), []).append(alert)
        else:
            global_rules.append(alert["rule_id"])
            sev = alert["severity"]
            if global_severity is None or ["INFO", "REVIEW", "BLOCK"].index(sev) > ["INFO", "REVIEW", "BLOCK"].index(global_severity):
                global_severity = sev

    flags, reasons = [], []
    for _, row in merged.iterrows():
        missing = row["presence"] != "both" or pd.isna(row.get("value_a")) or pd.isna(row.get("value_b"))
        row_alerts = by_key.get((row["iso3"], row["year"]), [])
        severities = [a["severity"] for a in row_alerts]
        if global_severity:
            severities.append(global_severity)
        if missing:
            flags.append("MISSING")
            reasons.append("Thiếu số liệu ở một nguồn")
            continue
        if not severities:
            flags.append("OK")
            reasons.append("")
            continue
        top = max(severities, key=lambda s: ["INFO", "REVIEW", "BLOCK"].index(s))
        flags.append(top)
        ids = [a["rule_id"] for a in row_alerts] + global_rules
        reasons.append("; ".join(sorted(set(ids))))
    merged["quality_flag"] = flags
    merged["quality_reason"] = reasons
    return merged


def detect_all(
    a: pd.DataFrame,
    b: pd.DataFrame,
    rules: dict,
    *,
    year_start: int | None = None,
    year_end: int | None = None,
    mapping_confirmed: bool = True,
    schema_issues: list[dict] | None = None,
) -> dict:
    version = rules["version"]
    alerts: list[dict] = []
    alerts += schema_alerts(schema_issues, rules)

    work_a, work_b = a.copy(), b.copy()
    if year_start is not None:
        work_a = work_a[work_a["year"].isna() | (work_a["year"] >= year_start)]
        work_b = work_b[work_b["year"].isna() | (work_b["year"] >= year_start)]
    if year_end is not None:
        work_a = work_a[work_a["year"].isna() | (work_a["year"] <= year_end)]
        work_b = work_b[work_b["year"].isna() | (work_b["year"] <= year_end)]

    alerts += key_alerts(work_a, rules)
    alerts += key_alerts(work_b, rules)
    alerts += duplicate_alerts(work_a, rules)
    alerts += duplicate_alerts(work_b, rules)
    alerts += period_alerts(work_a, work_b, rules, year_start, year_end)
    unit_list, blocked = unit_alerts(work_a, work_b, rules)
    alerts += unit_list

    merged, stats = outer_join(work_a, work_b)
    alerts += value_alerts(merged, rules, blocked)
    alerts = finalize_alerts(alerts, version)
    merged = apply_quality_flags(merged, alerts)

    schema_block = any(a["rule_id"] == "SCHEMA_COLUMN" and a["severity"] == "BLOCK" for a in alerts)
    stats["comparison_blocked"] = bool(blocked or schema_block)
    stats["blocked_indicators"] = sorted(blocked)
    counts = {sev: 0 for sev in ("BLOCK", "REVIEW", "INFO")}
    for alert in alerts:
        counts[alert["severity"]] += 1
    stats["alerts_by_severity"] = counts
    stats["alert_count"] = len(alerts)
    stats["rules_version"] = version
    return {"alerts": alerts, "merged": merged, "stats": stats, "rules_version": version}
