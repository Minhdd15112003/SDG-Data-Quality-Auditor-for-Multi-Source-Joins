"""Đo chất lượng phát hiện trên benchmark, có bootstrap CI và McNemar."""

from __future__ import annotations

import random


def _prf(tp: int, fp: int, fn: int) -> tuple[float, float, float]:
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = (2 * precision * recall / (precision + recall)
          if precision + recall else 0.0)
    return precision, recall, f1


def _case_stats(case: dict, predictions: list[dict]) -> dict:
    expected = set(case.get("expected", []))
    got = {p["type"] for p in predictions}
    tp = len(expected & got)
    fp = len(got - expected)
    fn = len(expected - got)
    exact = got == expected
    localized = None
    anchor_geo = case.get("anchor_geo")
    if anchor_geo and expected:
        anchor_period = case.get("anchor_period")
        localized = any(
            p["type"] in expected
            and p.get("geo_code") == anchor_geo
            and (anchor_period is None or p.get("period") == anchor_period)
            for p in predictions
        )
    return {"tp": tp, "fp": fp, "fn": fn, "exact": exact,
            "localized": localized, "clean_fp": bool(got) if not expected else None}


def score(cases: list[dict], predictions: dict[str, list[dict]]) -> dict:
    """Micro P/R/F1 theo (case, type); exact match theo case."""
    totals = {"tp": 0, "fp": 0, "fn": 0, "exact": 0}
    families: dict[str, dict] = {}
    clean_total = clean_fp = 0
    loc_total = loc_hit = 0
    per_case: dict[str, dict] = {}

    for case in cases:
        preds = predictions.get(case["case_id"], [])
        stats = _case_stats(case, preds)
        per_case[case["case_id"]] = stats
        for key in ("tp", "fp", "fn"):
            totals[key] += stats[key]
        totals["exact"] += int(stats["exact"])
        family = families.setdefault(case["family"], {
            "cases": 0, "exact": 0, "tp": 0, "fp": 0, "fn": 0,
        })
        family["cases"] += 1
        family["exact"] += int(stats["exact"])
        for key in ("tp", "fp", "fn"):
            family[key] += stats[key]
        if stats["clean_fp"] is not None:
            clean_total += 1
            clean_fp += int(stats["clean_fp"])
        if stats["localized"] is not None:
            loc_total += 1
            loc_hit += int(stats["localized"])

    precision, recall, f1 = _prf(totals["tp"], totals["fp"], totals["fn"])
    for family in families.values():
        family["precision"], family["recall"], family["f1"] = _prf(
            family["tp"], family["fp"], family["fn"])
        family["exact_rate"] = family["exact"] / family["cases"]
    return {
        "cases": len(cases),
        "tp": totals["tp"], "fp": totals["fp"], "fn": totals["fn"],
        "precision": precision, "recall": recall, "f1": f1,
        "exact_match": totals["exact"] / len(cases) if cases else 0.0,
        "clean_cases": clean_total,
        "clean_false_positive_rate": clean_fp / clean_total if clean_total else 0.0,
        "localization_cases": loc_total,
        "localization_rate": loc_hit / loc_total if loc_total else 0.0,
        "by_family": families,
        "per_case": per_case,
    }


def consistency(predictions: dict[str, list[dict]]) -> dict:
    """Một issue id chỉ được một message; một message_key chỉ một câu chữ."""
    by_id: dict[str, tuple] = {}
    by_key: dict[str, str] = {}
    issues = 0
    violations = 0
    for case_id, case_predictions in predictions.items():
        for item in case_predictions:
            issues += 1
            identity = (case_id, item.get("id") or (
                item["type"], item.get("geo_code"), item.get("period")))
            key = item.get("message_key", "")
            text = item.get("explanation", "")
            if identity in by_id and by_id[identity] != (key, text):
                violations += 1
            else:
                by_id.setdefault(identity, (key, text))
            if key in by_key and by_key[key] != text:
                violations += 1
            else:
                by_key.setdefault(key, text)
    return {"issues": issues, "violations": violations,
            "consistent": violations == 0}


def bootstrap_ci(cases: list[dict], predictions: dict[str, list[dict]],
                 n: int = 2000, seed: int = 7) -> dict:
    """CI 95% cho F1 micro và exact match, resample theo case."""
    rng = random.Random(seed)
    f1s, exacts = [], []
    for _ in range(n):
        sample = [rng.choice(cases) for _ in cases]
        stats = score(sample, predictions)
        f1s.append(stats["f1"])
        exacts.append(stats["exact_match"])
    f1s.sort()
    exacts.sort()

    def interval(values):
        lo = values[int(0.025 * (len(values) - 1))]
        hi = values[int(0.975 * (len(values) - 1))]
        return [round(lo, 4), round(hi, 4)]

    return {"f1": interval(f1s), "exact_match": interval(exacts),
            "resamples": n}


def paired_delta(cases: list[dict], base: dict[str, list[dict]],
                 other: dict[str, list[dict]], n: int = 2000,
                 seed: int = 11) -> dict:
    """Chênh lệch F1/exact của 2 arm trên cùng case + McNemar exact match."""
    base_score = score(cases, base)
    other_score = score(cases, other)
    rng = random.Random(seed)
    deltas = []
    for _ in range(n):
        sample = [rng.choice(cases) for _ in cases]
        deltas.append(score(sample, other)["f1"] - score(sample, base)["f1"])
    deltas.sort()
    lo = deltas[int(0.025 * (len(deltas) - 1))]
    hi = deltas[int(0.975 * (len(deltas) - 1))]

    base_exact = base_score["per_case"]
    other_exact = other_score["per_case"]
    base_only = sum(1 for cid, s in base_exact.items()
                    if s["exact"] and not other_exact[cid]["exact"])
    other_only = sum(1 for cid, s in other_exact.items()
                     if s["exact"] and not base_exact[cid]["exact"])
    discordant = base_only + other_only
    # McNemar không hiệu chỉnh; n nhỏ thì đọc kèm CI.
    if discordant:
        from math import erfc, sqrt
        chi = (abs(base_only - other_only) - 1) ** 2 / discordant
        p_value = erfc(sqrt(max(0.0, chi) / 2))
    else:
        p_value = 1.0
    return {
        "base_f1": base_score["f1"], "other_f1": other_score["f1"],
        "delta_f1": other_score["f1"] - base_score["f1"],
        "delta_f1_ci": [round(lo, 4), round(hi, 4)],
        "base_exact": base_score["exact_match"],
        "other_exact": other_score["exact_match"],
        "base_only": base_only, "other_only": other_only,
        "mcnemar_p": round(p_value, 4),
    }
