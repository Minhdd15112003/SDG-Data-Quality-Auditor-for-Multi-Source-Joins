"""Tổng hợp điểm human eval đã chấm: mean ± SD theo chế độ + CI chênh lệch.

Chạy sau khi điền 4 cột điểm 1–5 trong benchmark/human_eval_blind.csv:
  python scripts/summarize_human_eval.py
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCORE_COLS = (
    "diem_grounded_1_5",
    "diem_neu_nguon_quy_tac_hang_1_5",
    "diem_cu_the_1_5",
    "diem_khong_claim_bua_1_5",
)
MODES = ("template", "ai_nokb", "ai_kb")


def _score(row: dict) -> float | None:
    values = []
    for col in SCORE_COLS:
        raw = str(row.get(col, "")).strip()
        if not raw:
            return None
        try:
            values.append(float(raw))
        except ValueError:
            return None
    return sum(values) / len(values)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", default=str(ROOT / "benchmark/human_eval_blind.csv"))
    parser.add_argument("--key", default=str(ROOT / "benchmark/human_eval_key.json"))
    args = parser.parse_args()

    rows = list(csv.DictReader(open(args.csv, encoding="utf-8-sig")))
    key = json.loads(Path(args.key).read_text(encoding="utf-8"))
    scored = {}
    for row in rows:
        value = _score(row)
        if value is not None:
            scored[row["item_id"]] = value
    if not scored:
        print("Chưa có điểm. Điền 4 cột điểm 1–5 rồi chạy lại.")
        return 1

    by_mode: dict[str, list[float]] = {mode: [] for mode in MODES}
    by_case: dict[tuple[str, str], float] = {}
    for item_id, value in scored.items():
        meta = key[item_id]
        by_mode[meta["mode"]].append(value)
        by_case[(meta["case_id"], meta["mode"])] = value

    print(f"Đã chấm {len(scored)}/{len(rows)} dòng\n")
    print("| Chế độ | n | Mean | SD |")
    print("|---|---|---|---|")
    for mode in MODES:
        values = by_mode[mode]
        if not values:
            continue
        sd = statistics.stdev(values) if len(values) > 1 else 0.0
        print(f"| {mode} | {len(values)} | {statistics.mean(values):.2f} "
              f"| {sd:.2f} |")

    def paired(other: str) -> list[float]:
        out = []
        for case in {case for case, _mode in by_case}:
            base = by_case.get((case, "template"))
            value = by_case.get((case, other))
            if base is not None and value is not None:
                out.append(value - base)
        return out

    rng = random.Random(7)
    for other in ("ai_nokb", "ai_kb"):
        diffs = paired(other)
        if not diffs:
            continue
        boots = []
        for _ in range(2000):
            sample = [rng.choice(diffs) for _ in diffs]
            boots.append(sum(sample) / len(sample))
        boots.sort()
        lo = boots[int(0.025 * (len(boots) - 1))]
        hi = boots[int(0.975 * (len(boots) - 1))]
        print(f"\n{other} - template: Δ = {statistics.mean(diffs):+.2f} "
              f"(CI 95% [{lo:+.2f}, {hi:+.2f}], n={len(diffs)} cặp)")
    print("\nĐây là đánh giá chủ quan 1 người chấm; CI chỉ mô tả bất định của mẫu.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
