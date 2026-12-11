"""Chạy ablation trên benchmark: A rules-only, B AI, C AI+BM25, D AI+KB rộng.

Ví dụ:
  python scripts/run_ablation.py --cases dev --arms A
  python scripts/run_ablation.py --cases dev --arms A,B,C,D
  python scripts/run_ablation.py --cases test --arms A --report
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from qa import ai, benchmark, metrics, rag  # noqa: E402

CACHE = benchmark.BENCH_DIR / "ai_cache"
BATCH = 8


def _chunks(items: list, size: int):
    for start in range(0, len(items), size):
        yield items[start:start + size]


def _review(config: ai.AIConfig, issues, kb_by_issue):
    key = ai.prompt_hash(issues, [], kb_by_issue, config.model)
    path = CACHE / f"{key[:20]}.json"
    if path.exists():
        return ai.AIResult(**json.loads(path.read_text(encoding="utf-8"))), True
    result = ai.review(issues, [], kb_by_issue, config=config)
    if result.status == "ok":
        CACHE.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(dataclasses.asdict(result), ensure_ascii=False),
            encoding="utf-8",
        )
    return result, False


def arm_ai(cases: list[dict], kb_k: int | None, batch_size: int = BATCH):
    """Rules + AI review/proposal. AI không được xoá issue của rules."""
    config = ai.AIConfig.from_env()
    predictions: dict[str, list[dict]] = {}
    stats = {"calls": 0, "cached": 0, "offline": 0, "proposals": 0,
             "reclassify": 0, "errors": []}

    for batch in _chunks(cases, batch_size):
        issues = []
        for spec in batch:
            result = benchmark.detect_case(spec)
            predictions[spec["case_id"]] = benchmark.predictions_from_result(
                result)
            for issue in result.issues:
                issue.id = f"{spec['case_id']}::{issue.id}"
                issues.append(issue)
        kb_by_issue = (
            {issue.id: rag.retrieve_for_issue(issue, k=kb_k) for issue in issues}
            if kb_k else {}
        )
        result, cached = _review(config, issues, kb_by_issue)
        stats["cached" if cached else "calls"] += 1
        if result.status != "ok":
            stats["offline"] += 1
            stats["errors"].extend(result.errors[:2])
            continue

        reclassify_by_id = {
            issue_id: review["proposed_type"]
            for issue_id, review in result.reviews.items()
            if review["verdict"] == "reclassify" and review["proposed_type"]
        }
        for case_id, items in predictions.items():
            for item in items:
                proposed = reclassify_by_id.get(item.get("id"))
                if proposed and proposed != item["type"]:
                    item["type"] = proposed
                    item["ai_reclassified"] = True
                    stats["reclassify"] += 1

        for proposal in result.proposals:
            case_id = proposal.get("case_id")
            if case_id not in predictions:
                stats["errors"].append(
                    f"proposal không rõ case: {proposal.get('geo_code')}")
                continue
            predictions[case_id].append({
                "id": f"ai|{proposal['type']}|{proposal.get('geo_code')}|"
                      f"{proposal.get('period')}",
                "type": proposal["type"],
                "geo_code": proposal.get("geo_code"),
                "period": proposal.get("period"),
                "rule": "AI",
                "message_key": "",
                "explanation": "",
                "ai_proposal": True,
            })
            stats["proposals"] += 1
    return predictions, stats


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", choices=["dev", "test"], default="dev")
    parser.add_argument("--arms", default="A")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--batch", type=int, default=BATCH)
    parser.add_argument("--report", action="store_true",
                        help="thêm bootstrap CI + delta so với arm A")
    args = parser.parse_args()

    cases = benchmark.load_cases(args.cases)
    if args.limit:
        cases = cases[:args.limit]
    arms = [a.strip().upper() for a in args.arms.split(",") if a.strip()]
    out = {"cases": args.cases, "n": len(cases), "arms": {}}

    predictions: dict[str, dict] = {}
    for arm in arms:
        if arm == "A":
            preds = benchmark.rule_predictions(cases)
            stats = {}
        elif arm == "B":
            preds, stats = arm_ai(cases, None, args.batch)
        elif arm == "C":
            preds, stats = arm_ai(cases, 2, args.batch)
        elif arm == "D":
            preds, stats = arm_ai(cases, 8, args.batch)
        else:
            print(f"arm lạ: {arm}")
            return 2
        predictions[arm] = preds
        score = metrics.score(cases, preds)
        entry = {
            "precision": round(score["precision"], 4),
            "recall": round(score["recall"], 4),
            "f1": round(score["f1"], 4),
            "tp": score["tp"], "fp": score["fp"], "fn": score["fn"],
            "exact_match": round(score["exact_match"], 4),
            "clean_false_positive_rate": round(
                score["clean_false_positive_rate"], 4),
            "localization_rate": round(score["localization_rate"], 4),
            "by_family": {k: {"cases": v["cases"],
                              "exact_rate": round(v["exact_rate"], 4),
                              "recall": round(v["recall"], 4)}
                          for k, v in score["by_family"].items()},
            "consistency": metrics.consistency(preds),
            "ai": stats,
        }
        if args.report:
            entry["ci"] = metrics.bootstrap_ci(cases, preds)
            if "A" in predictions and arm != "A":
                entry["vs_A"] = metrics.paired_delta(
                    cases, predictions["A"], preds)
        out["arms"][arm] = entry
        print(f"{arm}: P={entry['precision']:.3f} R={entry['recall']:.3f} "
              f"F1={entry['f1']:.3f} exact={entry['exact_match']:.3f} "
              f"cleanFP={entry['clean_false_positive_rate']:.3f}")
        if stats:
            print(f"   AI calls={stats['calls']} cached={stats['cached']} "
                  f"offline={stats['offline']} proposals={stats['proposals']} "
                  f"reclassify={stats['reclassify']}")

    benchmark.BENCH_DIR.mkdir(exist_ok=True)
    path = benchmark.BENCH_DIR / f"results_{args.cases}.json"
    merged = {}
    if path.exists():
        merged = json.loads(path.read_text(encoding="utf-8"))
    merged.setdefault("cases", args.cases)
    merged.setdefault("n", len(cases))
    merged.setdefault("arms", {}).update(out["arms"])
    path.write_text(json.dumps(merged, ensure_ascii=False, indent=2),
                    encoding="utf-8")
    print(f"-> {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
