"""Chạy đánh giá end-to-end và ghi báo cáo Responsible AI."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from src.evaluate import run_all  # noqa: E402


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    metrics = run_all()
    print(f"Đã ghi reports/rai_report.md và reports/metrics.json")
    print(f"Seed đánh giá: {metrics['eval_seeds']}")
    for group, stats in metrics["groups"].items():
        print(
            f"  {group:10s} TP={stats['tp']:3d} FP={stats['fp']:3d} FN={stats['fn']:3d} "
            f"P={stats['precision']} R={stats['recall']}"
        )
    for key, stats in metrics["fairness"].items():
        print(
            f"  công bằng {key:6s} P={stats['precision']} R={stats['recall']} "
            f"FPR={stats['fpr']} n_keys={stats['n_keys']}"
        )
    print(f"Cảnh báo có sẵn: {metrics['preexisting']['total']}")
    print(f"An toàn: {metrics['safety']['flagged']}/{metrics['safety']['true_missing']}")
    sources = metrics.get("detector_sources") or {}
    base = (sources.get("baseline") or {}).get("detector_source", "—")
    tuning = [v.get("detector_source") for v in (sources.get("tuning") or {}).values()]
    evals = [v.get("detector_source") for v in (sources.get("eval") or {}).values()]
    print(f"Nguồn phát hiện: baseline={base}; tuning={tuning}; eval={evals}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
