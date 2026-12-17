"""Chạy bộ tiêm lỗi, chấm điểm và tổng hợp minh chứng Responsible AI."""

from __future__ import annotations

import json
import math
import tempfile
from collections import Counter
from pathlib import Path

import pandas as pd

from src import ai, audit, privacy
from src.ai_detect import DECISIONS_DIR, detect_with_ai
from src.inject import inject_pair, write_injected
from src.load import (
    LoadError, frame_from_mapping, load_sample_pair, read_csv_bytes, suggest_mapping,
)
from src.normalize import normalize_frame
from src.privacy import safe_export
from src.rules import detect_all, load_rules

ROOT = Path(__file__).resolve().parents[1]
RULE_TO_GROUP = {
    "PERIOD_MISSING_ONE": "period",
    "PERIOD_GAP_BOTH": "period",
    "UNIT_SCALE_SUSPECT": "unit",
    "UNIT_DECLARED_MISMATCH": "unit",
    "VALUE_DIFF": "unit",
    "KEY_UNMAPPED": "key",
    "KEY_NAME_MISMATCH": "key",
    "KEY_DUPLICATE": "duplicate",
    "SCHEMA_COLUMN": "schema",
    "KEY_FORMAT": "format",
}
GROUPS = ["period", "unit", "key", "duplicate", "schema", "format"]


def _rule_groups(rules: dict | None) -> dict[str, str]:
    """Lấy nhóm lỗi từ config; bảng hard-code chỉ là dự phòng cho config cũ."""
    merged = dict(RULE_TO_GROUP)
    if rules:
        merged.update(rules.get("groups") or {})
    return merged


def _base(path: str | None) -> str:
    return Path(path).name if path else ""


def _num(value) -> bool:
    return value is not None and not (isinstance(value, float) and math.isnan(value))


def clean_pair() -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    pair = load_sample_pair("pair1")
    indicator = pair["pair"]["indicator"]
    a = normalize_frame(pair["a"], code_scheme="m49", indicator_default=indicator)
    b = normalize_frame(pair["b"], code_scheme="iso3", indicator_default=indicator)
    return a, b, pair


def baseline_alerts(a: pd.DataFrame, b: pd.DataFrame, rules: dict, *,
                    raw_a: pd.DataFrame | None = None, raw_b: pd.DataFrame | None = None,
                    store_path: Path | None = None, use_ai: bool = True) -> dict:
    return detect_with_ai(
        a, b, rules, raw_a=raw_a, raw_b=raw_b,
        store_path=store_path, use_ai=use_ai,
    )


def _sig(alert: dict) -> tuple:
    return (alert["rule_id"], alert.get("iso3"), alert.get("year"))


def alert_matches_gt(alert: dict, gt: dict, rules: dict | None = None) -> bool:
    group = _rule_groups(rules).get(alert["rule_id"])
    if group != gt.get("error_group"):
        return False
    if group == "schema":
        return _base(alert.get("source_file")) == _base(gt.get("source_file"))
    if group == "key":
        if _num(gt.get("iso3")) and alert.get("iso3") == gt.get("iso3"):
            return True
        if (gt.get("entity_name") and alert.get("year") == gt.get("year")
                and alert.get("evidence", {}).get("entity_name_raw") == gt.get("entity_name")):
            return True
        return False
    if group == "duplicate":
        return (alert.get("iso3") == gt.get("iso3")
                and alert.get("year") == gt.get("year")
                and _base(alert.get("source_file")) == _base(gt.get("source_file")))
    return alert.get("iso3") == gt.get("iso3") and alert.get("year") == gt.get("year")


def score_seed(seed: int, alerts: list[dict], gt_df: pd.DataFrame,
               baseline: list[dict], merged: pd.DataFrame,
               third_map: dict[str, str], *, rules: dict | None = None) -> dict:
    rule_groups = _rule_groups(rules)
    group_order = list(dict.fromkeys([*GROUPS, *rule_groups.values()]))
    gt = gt_df.to_dict("records")
    matched_gt: set[int] = set()
    matched_alerts: set[int] = set()
    for i, alert in enumerate(alerts):
        for j, item in enumerate(gt):
            if j in matched_gt:
                continue
            if alert_matches_gt(alert, item, rules):
                matched_gt.add(j)
                matched_alerts.add(i)
                break

    tp_by_group = Counter()
    fn_by_group = Counter()
    type_detail: dict[str, dict[str, int]] = {}
    gt_by_group = Counter()
    for j, item in enumerate(gt):
        group = item.get("error_group")
        etype = item.get("error_type")
        gt_by_group[group] += 1
        detail = type_detail.setdefault(etype, {"tp": 0, "fn": 0})
        if j in matched_gt:
            tp_by_group[group] += 1
            detail["tp"] += 1
        else:
            fn_by_group[group] += 1
            detail["fn"] += 1

    baseline_sigs = {_sig(a) for a in baseline}
    fp_by_group = Counter()
    preexisting = 0
    fp_alerts = 0
    for i, alert in enumerate(alerts):
        if i in matched_alerts:
            continue
        if _sig(alert) in baseline_sigs:
            preexisting += 1
            continue
        fp_alerts += 1
        fp_by_group[rule_groups.get(alert["rule_id"], "other")] += 1

    groups = {}
    if fp_by_group.get("other"):
        group_order.append("other")
    for group in group_order:
        tp, fn, fp = tp_by_group[group], fn_by_group[group], fp_by_group[group]
        precision = tp / (tp + fp) if tp + fp else None
        recall = tp / (tp + fn) if tp + fn else None
        f1 = (2 * precision * recall / (precision + recall)) if precision and recall else None
        groups[group] = {
            "tp": tp, "fp": fp, "fn": fn,
            "n_gt": gt_by_group[group],
            "precision": precision, "recall": recall, "f1": f1,
        }

    keys_by_third = {"top": set(), "bottom": set()}
    for _, row in merged.iterrows():
        third = third_map.get(row["iso3"])
        if third in keys_by_third:
            keys_by_third[third].add((row["iso3"], row["year"]))

    fair = {k: {"tp": 0, "fp": 0, "fn": 0, "n_gt": 0, "n_keys": len(keys_by_third[k])}
            for k in ("top", "bottom")}
    for j, item in enumerate(gt):
        iso = item.get("original_iso3") or item.get("iso3")
        third = third_map.get(iso)
        if third in fair:
            fair[third]["n_gt"] += 1
            if j in matched_gt:
                fair[third]["tp"] += 1
            else:
                fair[third]["fn"] += 1
    for i, alert in enumerate(alerts):
        if i in matched_alerts or _sig(alert) in baseline_sigs:
            continue
        third = third_map.get(alert.get("iso3"))
        if third in fair:
            fair[third]["fp"] += 1

    return {
        "seed": seed,
        "groups": groups,
        "type_detail": type_detail,
        "total": {
            "tp": len(matched_gt), "fn": len(gt) - len(matched_gt),
            "fp": fp_alerts, "preexisting": preexisting, "n_gt": len(gt),
            "n_alerts": len(alerts),
        },
        "fairness": fair,
    }


def completeness_thirds(a: pd.DataFrame, b: pd.DataFrame,
                        year_start: int | None = None,
                        year_end: int | None = None) -> tuple[dict[str, str], dict[str, int]]:
    a_years = a[a["value"].notna()].groupby("iso3")["year"].apply(set).to_dict()
    b_years = b[b["value"].notna()].groupby("iso3")["year"].apply(set).to_dict()
    entities = sorted(set(a_years) | set(b_years))
    scores = {iso: len(a_years.get(iso, set()) & b_years.get(iso, set())) for iso in entities}
    ordered = sorted(entities, key=lambda iso: (-scores[iso], iso))
    n = len(ordered)
    if n < 3:
        return {}, {}
    size = max(1, n // 3)
    top = ordered[:size]
    bottom = ordered[-size:]
    mapping = {iso: ("top" if iso in top else "bottom" if iso in bottom else "mid") for iso in ordered}
    return mapping, {iso: scores[iso] for iso in ordered}


def load_injected(path: Path, side: str, scheme: str, indicator: str,
                  unit_default: str) -> tuple[pd.DataFrame, list[dict], pd.DataFrame]:
    df = read_csv_bytes(path.read_bytes(), path.name)
    mapping = suggest_mapping(list(df.columns))
    renamed = "gia_tri" in df.columns and "value" not in df.columns
    raw = frame_from_mapping(
        df, filename=path.name, source_id=side, mapping=mapping,
        code_scheme=scheme, indicator_default=indicator, unit_default=unit_default,
    )
    normalized = normalize_frame(raw, code_scheme=scheme, indicator_default=indicator,
                                 unit_default=unit_default)
    issues = []
    if renamed:
        issues.append({
            "side": side, "source_file": path.name, "role": "value",
            "suggested_column": "gia_tri", "confirmed": False,
        })
    return normalized, issues, raw


def run_seed(seed: int, a: pd.DataFrame, b: pd.DataFrame, rules: dict,
             baseline: list[dict], third_map: dict[str, str], out_root: Path,
             year_start: int, year_end: int, *,
             store_path: Path | None = None, use_ai: bool = True,
             disabled_reason: str | None = None) -> tuple[dict, dict]:
    injected = inject_pair(a, b, seed, errors_per_type=6, third_map=third_map,
                            year_start=year_start, year_end=year_end)
    out_dir = out_root / f"seed_{seed}"
    paths = write_injected(injected, out_dir)
    bad_a, issues_a, raw_a = load_injected(paths["A"], "A", "m49", "17.8.1", "PERCENT")
    bad_b, issues_b, raw_b = load_injected(paths["B"], "B", "iso3", "17.8.1", "PERCENT")
    result = detect_with_ai(
        bad_a, bad_b, rules, raw_a=raw_a, raw_b=raw_b,
        mapping_confirmed=False, schema_issues=issues_a + issues_b,
        store_path=store_path, use_ai=use_ai, disabled_reason=disabled_reason,
    )
    score = score_seed(seed, result["alerts"], injected["ground_truth"], baseline,
                       result["merged"], third_map, rules=rules)
    pd.DataFrame([
        {
            "alert_id": x["alert_id"], "rule_id": x["rule_id"], "severity": x["severity"],
            "iso3": x["iso3"], "year": x["year"], "source_file": x["source_file"],
            "source_row": x["source_row"],
            "decision_source": x.get("decision_source"),
            "evidence": json.dumps(x["evidence"], ensure_ascii=False),
        }
        for x in result["alerts"]
    ]).to_csv(out_dir / "alerts.csv", index=False, encoding="utf-8")
    return score, {
        "alerts": result["alerts"], "merged": result["merged"], "stats": result["stats"],
        "detector_source": result.get("detector_source"),
        "ai_meta": result.get("ai_meta") or {},
    }


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float | None, float | None]:
    if n <= 0:
        return None, None
    p = k / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, center - margin), min(1.0, center + margin)


def aggregate(scores: list[dict]) -> dict:
    summary = {}
    group_names = list(GROUPS)
    if scores:
        group_names += [g for g in scores[0]["groups"] if g not in group_names]
    for group in group_names:
        rows = [s["groups"][group] for s in scores]
        tp = sum(r["tp"] for r in rows)
        fp = sum(r["fp"] for r in rows)
        fn = sum(r["fn"] for r in rows)
        precisions = [r["precision"] for r in rows if r["precision"] is not None]
        recalls = [r["recall"] for r in rows if r["recall"] is not None]
        f1s = [r["f1"] for r in rows if r["f1"] is not None]
        summary[group] = {
            "tp": tp, "fp": fp, "fn": fn,
            "n_gt": sum(r["n_gt"] for r in rows),
            "precision": (sum(precisions) / len(precisions)) if precisions else None,
            "recall": (sum(recalls) / len(recalls)) if recalls else None,
            "f1": (sum(f1s) / len(f1s)) if f1s else None,
            "precision_min": min(precisions) if precisions else None,
            "precision_max": max(precisions) if precisions else None,
            "recall_min": min(recalls) if recalls else None,
            "recall_max": max(recalls) if recalls else None,
        }
    detail = {}
    for s in scores:
        for etype, counts in s["type_detail"].items():
            row = detail.setdefault(etype, {"tp": 0, "fn": 0})
            row["tp"] += counts["tp"]
            row["fn"] += counts["fn"]
    fair = {}
    for key in ("top", "bottom"):
        tp = sum(s["fairness"][key]["tp"] for s in scores)
        fp = sum(s["fairness"][key]["fp"] for s in scores)
        fn = sum(s["fairness"][key]["fn"] for s in scores)
        n_gt = sum(s["fairness"][key]["n_gt"] for s in scores)
        n_keys = sum(s["fairness"][key]["n_keys"] for s in scores)
        tn = max(0, n_keys - tp - fp)
        prec = tp / (tp + fp) if tp + fp else None
        rec = tp / (tp + fn) if tp + fn else None
        fpr = fp / (fp + tn) if fp + tn else None
        fair[key] = {
            "tp": tp, "fp": fp, "fn": fn, "tn": tn, "n_gt": n_gt, "n_keys": n_keys,
            "precision": prec, "recall": rec, "fpr": fpr,
            "precision_ci": wilson(tp, tp + fp),
            "recall_ci": wilson(tp, tp + fn),
            "fpr_ci": wilson(fp, fp + tn),
        }
    return {"groups": summary, "types": detail, "fairness": fair}


def safety_metric(a: pd.DataFrame, b: pd.DataFrame, year_start: int, year_end: int) -> dict:
    years = range(year_start, year_end + 1)
    a_set = set(zip(a.loc[a["value"].notna(), "iso3"], a.loc[a["value"].notna(), "year"]))
    b_set = set(zip(b.loc[b["value"].notna(), "iso3"], b.loc[b["value"].notna(), "year"]))
    entities = set(a["iso3"].dropna()) | set(b["iso3"].dropna())
    true_missing = {
        iso for iso in entities
        if any((iso, y) not in a_set or (iso, y) not in b_set for y in years)
    }
    merged, _ = __import__("src.merge", fromlist=["outer_join"]).outer_join(a, b)
    flagged = set()
    for iso in entities:
        rows = merged[merged["iso3"] == iso]
        if len(rows) < len(list(years)) or rows[["value_a", "value_b"]].isna().any(axis=1).any():
            flagged.add(iso)
    return {
        "flagged": len(flagged & true_missing),
        "true_missing": len(true_missing),
        "ratio": (len(flagged & true_missing) / len(true_missing)) if true_missing else 1.0,
    }


def _tiny_pair() -> tuple[pd.DataFrame, pd.DataFrame]:
    def norm(rows):
        raw = pd.DataFrame(rows)
        return normalize_frame(raw, code_scheme="auto", indicator_default="X")
    common = [
        {"source_id": "A", "source_file": "A.csv", "source_row": 2,
         "entity_code_raw": "AFG", "entity_name_raw": "Afghanistan", "year_raw": "2020",
         "indicator_raw": "X", "dimensions_raw": "", "value_raw": "10", "unit_raw": "PERCENT"},
        {"source_id": "A", "source_file": "A.csv", "source_row": 3,
         "entity_code_raw": "ALB", "entity_name_raw": "Albania", "year_raw": "2020",
         "indicator_raw": "X", "dimensions_raw": "", "value_raw": "20", "unit_raw": "PERCENT"},
    ]
    a = norm(common)
    b = norm([{**r, "source_id": "B", "source_file": "B.csv"} for r in common])
    return a, b


def robustness_suite() -> list[dict]:
    rules = load_rules()
    a, b = _tiny_pair()
    results = []

    def check(name, fn):
        try:
            detail = fn()
            results.append({"case": name, "result": "ĐẠT", "detail": str(detail)})
        except Exception as exc:  # noqa: BLE001
            results.append({"case": name, "result": "KHÔNG ĐẠT", "detail": f"{type(exc).__name__}: {exc}"})

    def renamed_case():
        df = pd.DataFrame({
            "entity_code_raw": ["AFG"], "entity_name_raw": ["Afghanistan"],
            "year": ["2020"], "gia_tri": ["10"], "unit": ["PERCENT"], "indicator": ["X"],
        })
        mapping = suggest_mapping(list(df.columns))
        assert mapping.get("value") == "gia_tri", mapping
        raw = frame_from_mapping(df, filename="A.csv", source_id="A", mapping=mapping,
                                 code_scheme="auto", indicator_default="X", unit_default="PERCENT")
        normalized = normalize_frame(raw, code_scheme="auto", indicator_default="X")
        result = detect_all(normalized, b, rules, mapping_confirmed=False,
                           schema_issues=[{"side": "A", "source_file": "A.csv", "role": "value",
                                           "suggested_column": "gia_tri", "confirmed": False}])
        assert any(x["rule_id"] == "SCHEMA_COLUMN" for x in result["alerts"])
        return "ánh xạ được và báo SCHEMA_COLUMN"
    check("Đổi tên cột value → gia_tri", renamed_case)

    def duplicate_case():
        a_dup = pd.concat([a, a.iloc[[0]]], ignore_index=True)
        result = detect_all(a_dup, b, rules)
        assert any(x["rule_id"] == "KEY_DUPLICATE" for x in result["alerts"])
        assert len(result["merged"]) == 2, len(result["merged"])
        return "không nhân dòng sau ghép"
    check("Trùng khóa", duplicate_case)

    def unit_case():
        b_bad = b.copy()
        b_bad["unit"] = "COUNT"
        result = detect_all(a, b_bad, rules)
        assert result["stats"]["comparison_blocked"]
        assert any(x["rule_id"] == "UNIT_DECLARED_MISMATCH" for x in result["alerts"])
        return "chặn so sánh"
    check("Đổi đơn vị khai báo", unit_case)

    def empty_case():
        try:
            read_csv_bytes(b"", "empty.csv")
        except LoadError:
            return "từ chối file rỗng"
        raise AssertionError("không chặn file rỗng")
    check("File rỗng", empty_case)

    def encoding_case():
        try:
            read_csv_bytes(b"\x81\x8d\x8f\x90\x9d", "bad.csv")
        except LoadError:
            return "từ chối encoding sai"
        raise AssertionError("không chặn encoding sai")
    check("Sai encoding", encoding_case)

    def large_case():
        try:
            read_csv_bytes(b"a" * (1024 * 1024 + 1), "big.csv", max_mb=1)
        except LoadError:
            return "từ chối file quá lớn"
        raise AssertionError("không chặn file lớn")
    check("File quá lớn", large_case)

    def formula_case():
        out = safe_export(
            pd.DataFrame({"iso3": ["AFG"], "value_a": ["=cmd|' /C calc'!A0"], "quality_flag": ["OK"]}),
            columns=["iso3", "value_a", "quality_flag"],
        ).decode("utf-8-sig")
        assert "'=cmd" in out, out
        return "vô hiệu hóa công thức"
    check("Chặn công thức độc hại khi xuất CSV", formula_case)
    return results


def privacy_suite() -> list[dict]:
    results = []
    df = pd.DataFrame({"email": ["an@example.com"], "value": ["1"]})
    try:
        privacy.assert_safe(df)
        results.append({"case": "File có cột email", "result": "KHÔNG ĐẠT", "detail": "không chặn"})
    except privacy.PrivacyError as exc:
        results.append({"case": "File có cột email", "result": "ĐẠT", "detail": f"chặn {len(exc.findings)} cột"})
    try:
        from src.load import scan_upload
        scan_upload(b"email,value\nan@example.com,1\n", "pii.csv")
        results.append({"case": "Nạp file có email", "result": "KHÔNG ĐẠT", "detail": "không chặn"})
    except privacy.PrivacyError:
        results.append({"case": "Nạp file có email", "result": "ĐẠT", "detail": "từ chối trước khi xử lý"})
    out = safe_export(
        pd.DataFrame({"email": ["an@example.com"], "iso3": ["AFG"], "value_a": [1], "quality_flag": ["OK"]}),
        columns=["iso3", "value_a", "quality_flag"],
    ).decode("utf-8-sig")
    ok = "email" not in out and "an@example.com" not in out
    results.append({"case": "File xuất chỉ chứa cột cho phép", "result": "ĐẠT" if ok else "KHÔNG ĐẠT",
                    "detail": "đã loại cột email" if ok else "còn cột email"})
    return results


def audit_suite() -> dict:
    with tempfile.TemporaryDirectory() as td:
        db = Path(td) / "audit.sqlite3"
        audit.init_db(db)
        audit.log_event("load", {"sha256": "abc"}, db)
        audit.log_event("review", {"decision": "ok"}, db)
        events = audit.read_events(db)
        mutation = audit.try_mutation(db)
        return {"events": len(events), "mutation": mutation, "ok": mutation.startswith("bị chặn") and len(events) == 2}


def explainability_metric(alerts: list[dict]) -> dict:
    row_level = [a for a in alerts if a.get("source_row") is not None]
    traceable = [a for a in row_level if a.get("raw_rows")]
    global_alerts = len(alerts) - len(row_level)
    return {
        "row_level": len(row_level),
        "traceable": len(traceable),
        "global": global_alerts,
        "ratio": (len(traceable) / len(row_level)) if row_level else 1.0,
    }


def _fmt(value) -> str:
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:.3f}"
    if isinstance(value, tuple) and len(value) == 2 and all(isinstance(x, (int, float)) for x in value):
        return f"{value[0]:.3f}–{value[1]:.3f}"
    return str(value)


def _table(headers: list[str], rows: list[list]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    lines += ["| " + " | ".join(_fmt(v) for v in row) + " |" for row in rows]
    return "\n".join(lines)


def _detector_rows(metrics: dict) -> list[list]:
    sources = metrics.get("detector_sources") or {}
    rows = []
    groups = [("baseline", sources.get("baseline"))]
    for key in ("tuning", "eval"):
        for seed, info in (sources.get(key) or {}).items():
            groups.append((f"{key} {seed}", info))
    for name, info in groups:
        if not info:
            continue
        meta = info.get("ai_meta") or {}
        rows.append([
            name,
            info.get("detector_source") or "—",
            meta.get("model") or "—",
            meta.get("prompt_version") or "—",
            meta.get("chunks"),
            f"{meta.get('live', 0)}/{meta.get('cache', 0)}/{meta.get('recorded', 0)}",
            meta.get("reason") or "",
        ])
    return rows


def render_report(metrics: dict) -> str:
    detector_rows = _detector_rows(metrics)
    detector_sources = sorted({row[1] for row in detector_rows if row[1] != "—"})
    lines = [
        "# Báo cáo minh chứng Responsible AI",
        "",
        "Báo cáo này được sinh tự động từ kết quả chạy thật của `scripts/run_eval.py`.",
        f"- Bộ quy tắc: phiên bản `{metrics['rules_version']}`",
        f"- Nguồn bộ phát hiện: {', '.join(detector_sources) if detector_sources else 'không rõ'}",
        f"- Seed đánh giá: {metrics['eval_seeds']}",
        f"- Seed hiệu chỉnh: {metrics['tuning_seeds']}",
        "",
        "## 1. Dữ liệu và phương pháp",
        "Cặp 1 (UN `IT_USE_ii99` và World Bank `IT.NET.USER.ZS`) được dùng để đo precision/recall.",
        "Mỗi seed tạo một bản sao lỗi bằng `src/inject.py`; bộ phát hiện không đọc ground truth.",
        "AI nhận dữ liệu thô đã ánh xạ theo lô địa phương, tự chọn `rule_id` trong `config/rules.yaml` "
        "và mức độ `BLOCK/REVIEW/INFO`; thiếu key hoặc lỗi AI thì cả lần chạy dùng bộ quy tắc dự phòng. "
        "Quyết định AI được lưu theo hash lô tại `reports/ai_decisions/` để chạy lại cùng seed cho "
        "cùng cảnh báo và cùng chỉ số.",
        "Lỗi chỉ được tiêm vào các khóa nằm trong khoảng năm đánh giá và có giá trị ở cả hai nguồn, "
        "để recall đo đúng các ô có thể so sánh được. Cảnh báo có sẵn trên dữ liệu sạch được chấm riêng, "
        "không tính vào TP/FP.",
        "",
        "### Nguồn quyết định phát hiện theo lần chạy",
        _table(
            ["Lần chạy", "Nguồn", "Model", "Prompt", "Số lô", "Live/cache/recorded", "Lý do fallback"],
            detector_rows,
        ) if detector_rows else "Không có dữ liệu nguồn phát hiện.",
    ]
    if len(detector_sources) > 1:
        lines.append("")
        lines.append("> **Cảnh báo:** các lần chạy dùng nguồn phát hiện khác nhau; chỉ số bên dưới "
                     "là tổng hợp thực tế theo từng seed, xem bảng nguồn ở trên.")
    elif detector_sources == ["rule_fallback"]:
        lines.append("")
        lines.append("> **Lưu ý:** toàn bộ lần đánh giá này dùng bộ quy tắc dự phòng; lý do cụ thể "
                     "ở cột cuối bảng nguồn. Không có cảnh báo AI nào được trộn vào chỉ số.")
    lines += [
        "",
        "### Cảnh báo có sẵn trên dữ liệu sạch",
    ]
    pre = metrics["preexisting"]
    tuning = metrics.get("tuning") or {}
    tuning_parts = [
        f"{name} P={s['precision']:.3f} R={s['recall']:.3f}"
        for name, s in tuning.items()
        if s.get("precision") is not None and s.get("recall") is not None
    ]
    if tuning_parts:
        for index, line in enumerate(lines):
            if "không tính vào TP/FP" in line:
                lines.insert(index + 1, "Kết quả trên seed hiệu chỉnh 1–3: " + "; ".join(tuning_parts) + ".")
                break
    lines.append(_table(["Quy tắc", "Số cảnh báo"],
                        [[k, v] for k, v in sorted(pre["by_rule"].items())]) if pre["by_rule"] else "Không có.")
    lines += [
        "",
        f"Tổng: {pre['total']} cảnh báo; mẫu gắn nhãn thủ công: `reports/preexisting_alerts_sample.csv`. "
        "Các cảnh báo này không được tính vào TP/FP.",
        "",
        "## 2. Hợp lệ, tin cậy — precision/recall theo nhóm lỗi",
        _table(
            ["Nhóm", "TP", "FP", "FN", "Precision (TB)", "Recall (TB)", "F1 (TB)", "Khoảng precision", "Khoảng recall"],
            [[g, s["tp"], s["fp"], s["fn"], s["precision"], s["recall"], s["f1"],
              (s["precision_min"], s["precision_max"]),
              (s["recall_min"], s["recall_max"])]
             for g, s in metrics["groups"].items()],
        ),
        "",
        "### Chi tiết theo kiểu tiêm lỗi",
        _table(["Kiểu lỗi", "TP", "FN"],
               [[k, v["tp"], v["fn"]] for k, v in sorted(metrics["types"].items())]),
        "",
    ]
    all_perfect = all(
        (s["precision"] in (None, 1.0) and s["recall"] in (None, 1.0))
        for s in metrics["groups"].values()
    )
    if all_perfect:
        lines.append("> **Cảnh báo:** kết quả 100% ở mọi nhóm là dấu hiệu bộ test quá dễ hoặc rò rỉ; cần kiểm tra lại.")
        lines.append("")

    lines += [
        "## 3. Công bằng — nhóm đầy đủ dữ liệu cao nhất và thấp nhất",
        _table(
            ["Nhóm", "TP", "FP", "FN", "TN", "Precision", "CI 95%", "Recall", "CI 95%", "FPR", "CI 95%", "n GT", "n khóa"],
            [[k, v["tp"], v["fp"], v["fn"], v["tn"], v["precision"], v["precision_ci"],
              v["recall"], v["recall_ci"], v["fpr"], v["fpr_ci"], v["n_gt"], v["n_keys"]]
             for k, v in metrics["fairness"].items()],
        ),
        "",
        "## 4. Bảo mật, chống chịu",
        _table(["Ca", "Kết quả", "Chi tiết"], [[r["case"], r["result"], r["detail"]] for r in metrics["robustness"]]),
        "",
        "## 5. An toàn, tác động",
        f"- Địa phương thiếu số liệu được gắn cờ: **{metrics['safety']['flagged']}/{metrics['safety']['true_missing']}** "
        f"({metrics['safety']['ratio']:.1%}), mục tiêu 100%.",
        "",
        "## 6. Giải thích",
        f"- Cảnh báo mức dòng truy được về `source_file` + `source_row`: **{metrics['explainability']['traceable']}/"
        f"{metrics['explainability']['row_level']}** ({metrics['explainability']['ratio']:.1%}).",
        f"- Cảnh báo mức bảng/cột (schema, đơn vị khai báo): {metrics['explainability']['global']}.",
        "",
        "## 7. Riêng tư",
        _table(["Ca", "Kết quả", "Chi tiết"], [[r["case"], r["result"], r["detail"]] for r in metrics["privacy"]]),
        "",
        "## 8. Trách nhiệm, minh bạch",
        f"- SQLite append-only: {metrics['audit']['events']} sự kiện đọc lại được; thử sửa: {metrics['audit']['mutation']}.",
        "",
        "## 9. Hạn chế",
        "- Hai nguồn Internet/băng rộng đều do ITU cung cấp nên không độc lập; khớp nhau không chứng minh dữ liệu đúng.",
        "- Bộ tiêm lỗi chỉ dựa trên cặp 1 và một số kiểu lỗi tổng hợp; chưa bao phủ lỗi ngữ nghĩa của chỉ tiêu.",
        "- AI có thể bỏ sót hoặc báo nhầm; mọi cảnh báo AI được kiểm tra rule_id, mức độ và tham chiếu hàng, "
        "và nếu một lô lỗi/không hợp lệ thì cả lần chạy chuyển sang bộ quy tắc dự phòng.",
        "- Khi có API key, lần chạy đầu gọi AI thật; các lần sau dùng lại quyết định đã lưu tại "
        "`reports/ai_decisions/` nên cùng seed cho cùng cảnh báo và chỉ số. Nếu nguồn phát hiện khác nhau "
        "giữa các seed, bảng nguồn ở mục 1 ghi rõ.",
        "- AI không sửa dữ liệu và không duyệt thay người; mọi kết quả vẫn cần người duyệt đối chiếu hàng gốc.",
        "- Chấm điểm theo một nhóm lỗi cho mỗi cảnh báo. Khi mã bị sửa thành mã không ánh xạ được, "
        "quy tắc PERIOD cũng báo thiếu năm ở khóa gốc; cảnh báo dây chuyền này bị tính FP cho nhóm period, "
        "nên precision của period thấp hơn các nhóm khác.",
        "- Vài FN còn lại do ô so sánh thiếu giá trị ở nguồn kia hoặc tên địa phương không phân giải được.",
        "- Nhóm công bằng chia theo độ đầy đủ dữ liệu, không phải theo thu nhập hay vùng địa lý.",
        "- Một số cảnh báo có sẵn (ví dụ mã WB không phải ISO3) vẫn tồn tại trong dữ liệu nguồn.",
        "- Chưa có dữ liệu cấp tỉnh/thành; bảng mã tách riêng để thay thế sau.",
        "",
        "## 10. Tái lập",
        "```powershell",
        "python scripts/run_eval.py",
        "```",
        "",
    ]
    return "\n".join(lines)


def _store_complete(path: Path) -> bool:
    if not path.exists():
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return bool(data.get("complete")) and isinstance(data.get("chunks"), dict)
    except (json.JSONDecodeError, OSError):
        return False


def _source_info(result: dict) -> dict:
    return {
        "detector_source": result.get("detector_source") or "rule_fallback",
        "ai_meta": result.get("ai_meta") or {},
    }


def run_all(*, eval_seeds: list[int] | None = None, tuning_seeds: list[int] | None = None,
            year_start: int = 2015, year_end: int = 2025,
            write: bool = True, out_root: Path | None = None) -> dict:
    eval_seeds = eval_seeds or [101, 102, 103, 104, 105]
    tuning_seeds = tuning_seeds or [1, 2, 3]
    rules = load_rules()
    a, b, pair = clean_pair()
    decisions_dir = DECISIONS_DIR
    baseline_store = decisions_dir / "baseline.json"
    seed_stores = {
        seed: decisions_dir / f"seed_{seed}.json"
        for seed in [*tuning_seeds, *eval_seeds]
    }
    stores_ready = _store_complete(baseline_store) and all(
        _store_complete(path) for path in seed_stores.values()
    )
    # Thiếu key và chưa có đủ quyết định đã lưu thì cả bộ đánh giá dùng cùng bộ quy tắc dự phòng.
    use_ai = bool(ai.available() or stores_ready)

    base_result = baseline_alerts(
        a, b, rules,
        raw_a=pair["a"], raw_b=pair["b"],
        store_path=baseline_store, use_ai=use_ai,
    )
    baseline = base_result["alerts"]
    detector_sources = {"baseline": _source_info(base_result), "tuning": {}, "eval": {}}
    disabled_reason = None
    if use_ai and base_result.get("detector_source") != "ai":
        # Baseline không dùng được AI thì tắt AI cho toàn bộ seed để cùng một bộ phát hiện.
        use_ai = False
        disabled_reason = ("Fallback đồng bộ theo baseline: "
                           + str((base_result.get("ai_meta") or {}).get("reason") or "AI không khả dụng"))
    third_map, _ = completeness_thirds(a, b, year_start, year_end)
    out_root = out_root or (ROOT / "data" / "eval")
    out_root.mkdir(parents=True, exist_ok=True)

    tuning_scores = []
    for seed in tuning_seeds:
        score, run = run_seed(
            seed, a, b, rules, baseline, third_map, out_root, year_start, year_end,
            store_path=seed_stores[seed], use_ai=use_ai, disabled_reason=disabled_reason,
        )
        tuning_scores.append(score)
        detector_sources["tuning"][str(seed)] = _source_info(run)
    scores = []
    first_run = None
    for seed in eval_seeds:
        score, run = run_seed(
            seed, a, b, rules, baseline, third_map, out_root, year_start, year_end,
            store_path=seed_stores[seed], use_ai=use_ai, disabled_reason=disabled_reason,
        )
        scores.append(score)
        detector_sources["eval"][str(seed)] = _source_info(run)
        if first_run is None:
            first_run = run

    metrics = aggregate(scores)
    metrics.update({
        "rules_version": rules["version"],
        "eval_seeds": eval_seeds,
        "tuning_seeds": tuning_seeds,
        "tuning": aggregate(tuning_scores)["groups"],
        "detector_sources": detector_sources,
        "preexisting": {
            "total": len(baseline),
            "by_rule": dict(Counter(x["rule_id"] for x in baseline)),
        },
        "safety": safety_metric(a, b, year_start, year_end),
        "robustness": robustness_suite(),
        "privacy": privacy_suite(),
        "audit": audit_suite(),
        "explainability": explainability_metric(baseline + (first_run["alerts"] if first_run else [])),
        "join_stats": first_run["stats"] if first_run else {},
    })

    if write:
        reports = ROOT / "reports"
        reports.mkdir(parents=True, exist_ok=True)
        (reports / "rai_report.md").write_text(render_report(metrics), encoding="utf-8")
        (reports / "metrics.json").write_text(
            json.dumps(metrics, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
        sample = pd.DataFrame(baseline[:10])
        if not sample.empty:
            sample["manual_label"] = ""
            sample["manual_note"] = ""
        sample.to_csv(reports / "preexisting_alerts_sample.csv", index=False, encoding="utf-8")
    return metrics
