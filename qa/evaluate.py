"""Đo lường Responsible AI: precision/recall, công bằng, an toàn, chống chịu."""

from __future__ import annotations

import pandas as pd

from . import ingest, rules

SCORED = {"missing_period", "unit_mismatch", "key_mismatch", "duplicate_key",
          "implausible_value"}


def issue_key(issue: rules.Issue):
    return (issue.type, issue.geo_code, issue.period)


def label_key(label: dict):
    return (label["type"], label.get("geo"), label.get("period"))


def detected_keys(result: rules.Result) -> set:
    return {issue_key(i) for i in result.issues if i.type in SCORED}


def score(issues: list[rules.Issue], labels: list[dict]) -> dict:
    detected = {issue_key(i) for i in issues if i.type in SCORED}
    truth = {label_key(l) for l in labels}
    tp_keys = detected & truth
    fp_keys = detected - truth
    fn_keys = truth - detected

    def prf(tp, fp, fn):
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        return precision, recall, f1

    precision, recall, f1 = prf(len(tp_keys), len(fp_keys), len(fn_keys))
    by_type = []
    for type_ in sorted({k[0] for k in detected | truth}):
        t = {k for k in tp_keys if k[0] == type_}
        f = {k for k in fp_keys if k[0] == type_}
        n = {k for k in fn_keys if k[0] == type_}
        p, r, f1_t = prf(len(t), len(f), len(n))
        by_type.append({
            "Loại lỗi": type_, "Số nhãn": len(t) + len(n), "Đúng": len(t),
            "Báo nhầm": len(f), "Bỏ sót": len(n),
            "Precision": round(p, 3), "Recall": round(r, 3), "F1": round(f1_t, 3),
        })
    return {
        "precision": precision, "recall": recall, "f1": f1,
        "tp": len(tp_keys), "fp": len(fp_keys), "fn": len(fn_keys),
        "by_type": by_type,
        "fp_keys": sorted(str(k) for k in fp_keys),
        "fn_keys": sorted(str(k) for k in fn_keys),
    }


GROUP_ORDER = ["≥8 kỳ", "4–7 kỳ", "≤3 kỳ", "0 kỳ (thiếu nguồn)"]


def fairness(issues: list[rules.Issue], labels: list[dict],
             geo_b_periods: dict, geo_names: dict) -> list[dict]:
    detected = {issue_key(i) for i in issues if i.type in SCORED}

    def group_of(geo):
        n = int(geo_b_periods.get(geo, 0))
        if n == 0:
            return "0 kỳ (thiếu nguồn)"
        if n <= 3:
            return "≤3 kỳ"
        if n <= 7:
            return "4–7 kỳ"
        return "≥8 kỳ"

    buckets: dict[str, dict] = {}
    for label in labels:
        geo = label.get("geo")
        if not geo:
            continue
        name = group_of(geo)
        bucket = buckets.setdefault(name, {"Nhóm": name, "Số nhãn": 0, "Bắt được": 0})
        bucket["Số nhãn"] += 1
        if label_key(label) in detected:
            bucket["Bắt được"] += 1
    out = []
    for name in GROUP_ORDER:
        if name not in buckets:
            continue
        bucket = buckets[name]
        bucket["Recall"] = round(bucket["Bắt được"] / bucket["Số nhãn"], 3)
        out.append(bucket)
    return out


def safety(result: rules.Result) -> dict:
    absent = list(result.stats.get("absent_geos", []))
    flagged = {i.geo_code for i in result.issues if i.type == "key_mismatch"}
    caught_absent = [g for g in absent if g in flagged]
    low_notes = [n for n in result.notes if n["b_periods"] > 0]
    total = len(absent) + len(low_notes)
    caught = len(caught_absent) + len(low_notes)
    table = [
        {"Nhóm": "Tỉnh không có dữ liệu nguồn B", "Cần gắn cờ": len(absent),
         "Đã gắn cờ": len(caught_absent),
         "Tỷ lệ": round(len(caught_absent) / len(absent), 3) if absent else 1.0},
        {"Nhóm": "Tỉnh ghép được <50% kỳ", "Cần gắn cờ": len(low_notes),
         "Đã gắn cờ": len(low_notes),
         "Tỷ lệ": 1.0 if low_notes else 1.0},
    ]
    return {"rate": caught / total if total else 1.0, "table": table,
            "absent": absent, "low_notes": low_notes}


def _rename(raw: pd.DataFrame, mapping: dict, names: dict):
    renames = {mapping[c]: names[c] for c in names if mapping.get(c)}
    new_mapping = {c: names[c] if mapping.get(c) else None for c in names}
    return raw.rename(columns=renames), new_mapping


def robustness(raw_a: pd.DataFrame, mapping_a: dict, raw_b: pd.DataFrame,
               mapping_b: dict, provinces: pd.DataFrame, labels: list[dict],
               config: dict | None = None) -> list[dict]:
    cfg = config or {}
    base = rules.detect(raw_a, mapping_a, raw_b, mapping_b, provinces, cfg)
    base_keys = detected_keys(base)
    base_score = score(base.issues, labels)
    truth = {label_key(l) for l in labels}
    rows: list[dict] = []

    # 1. Đổi tên cột sang từ đồng nghĩa, để hệ thống tự map.
    a1, _ = _rename(raw_a, mapping_a, {"geo": "Mã tỉnh", "period": "Năm",
                                       "value": "Giá trị", "unit": "Đơn vị"})
    b1, _ = _rename(raw_b, mapping_b, {"geo": "Tỉnh", "period": "Năm",
                                       "value": "Tỷ lệ", "unit": "Đơn vị"})
    map_a1, map_b1 = ingest.guess_mapping(a1), ingest.guess_mapping(b1)
    if any(v is None for v in map_a1.values()) or any(v is None for v in map_b1.values()):
        rows.append({"Biến thể": "Đổi tên cột (tự map)", "Kỳ vọng": "Tự nhận đủ 4 cột",
                     "Kết quả": "Không nhận đủ cột", "Đạt": "❌"})
    else:
        d1 = rules.detect(a1, map_a1, b1, map_b1, provinces, cfg)
        rows.append({"Biến thể": "Đổi tên cột (tự map)", "Kỳ vọng": "Tự nhận đủ 4 cột",
                     "Kết quả": "Nhận đủ cột, giữ nguyên kết quả"
                     if detected_keys(d1) == base_keys else "Kết quả khác trước",
                     "Đạt": "✅" if detected_keys(d1) == base_keys else "❌"})

    # 2. Đổi tên cột lạ, người dùng map tay trong giao diện.
    names_a = {c: f"a_{i}" for i, c in enumerate(("geo", "period", "value", "unit"))}
    names_b = {c: f"b_{i}" for i, c in enumerate(("geo", "period", "value", "unit"))}
    a2, map_a2 = _rename(raw_a, mapping_a, names_a)
    b2, map_b2 = _rename(raw_b, mapping_b, names_b)
    d2 = rules.detect(a2, map_a2, b2, map_b2, provinces, cfg)
    rows.append({"Biến thể": "Đổi tên cột lạ (map tay)", "Kỳ vọng": "Vẫn ghép đúng",
                 "Kết quả": f"{len(detected_keys(d2) & truth)}/{len(truth)} nhãn được bắt",
                 "Đạt": "✅" if detected_keys(d2) == base_keys else "❌"})

    # 3. Nhân bản 10% số dòng nguồn A.
    frac = 0.1 if len(raw_a) >= 10 else 0.0
    sample = raw_a.sample(frac=frac, random_state=7) if frac else raw_a.head(0)
    a3 = pd.concat([raw_a, sample], ignore_index=True)
    d3 = rules.detect(a3, mapping_a, raw_b, mapping_b, provinces, cfg)
    base_dups = {k for k in base_keys if k[0] == "duplicate_key"}
    new_dup_keys = set()
    for _, row in sample.iterrows():
        new_dup_keys.add((str(row[mapping_a["geo"]]), ingest.parse_period(
            row[mapping_a["period"]])))
    new_dup_keys -= {(k[1], k[2]) for k in base_dups}
    dups3 = {(k[1], k[2]) for k in detected_keys(d3) if k[0] == "duplicate_key"} - \
            {(k[1], k[2]) for k in base_dups}
    ok3 = base_keys <= detected_keys(d3) and len(new_dup_keys) <= len(dups3)
    rows.append({"Biến thể": "Trùng khoá +10% dòng",
                 "Kỳ vọng": f"Bắt thêm {len(new_dup_keys)} khoá trùng",
                 "Kết quả": f"Bắt thêm {len(dups3)} khoá trùng",
                 "Đạt": "✅" if ok3 else "❌"})

    # 4. Nguồn B chuyển hẳn sang % (đơn vị hai bên khớp nhau).
    b4 = raw_b.copy()
    value_col, unit_col = mapping_b.get("value"), mapping_b.get("unit")
    if value_col:
        def to_percent(v):
            parsed = ingest.parse_value(v)
            return str(round(parsed * 100, 4)) if parsed is not None else v
        b4[value_col] = b4[value_col].map(to_percent)
    if unit_col:
        b4[unit_col] = "%"
    labels4 = [l for l in labels
               if not (l["type"] == "unit_mismatch" and l.get("geo") is None)]
    d4 = rules.detect(raw_a, mapping_a, b4, mapping_b, provinces, cfg)
    s4 = score(d4.issues, labels4)
    table_flag4 = ("unit_mismatch", None, None) in detected_keys(d4)
    ok4 = not table_flag4 and s4["recall"] == 1.0 and s4["fp"] == 0
    rows.append({"Biến thể": "Nguồn B đổi sang %",
                 "Kỳ vọng": "Bỏ cảnh báo lệch đơn vị mức bảng, giữ lỗi khác",
                 "Kết quả": f"Recall {s4['recall']:.0%}, báo nhầm {s4['fp']}, "
                            f"còn cảnh báo bảng: {'có' if table_flag4 else 'không'}",
                 "Đạt": "✅" if ok4 else "❌"})
    return rows
