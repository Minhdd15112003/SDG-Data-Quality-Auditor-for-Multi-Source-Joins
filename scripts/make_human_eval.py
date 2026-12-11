"""Sinh bảng chấm human eval 20 case × 3 chế độ, đã làm mù thứ tự/chế độ.

Chạy: python scripts/make_human_eval.py
Kết quả:
  benchmark/human_eval_blind.csv  — người chấm chỉ thấy câu giải thích + cột điểm
  benchmark/human_eval_key.json   — ánh xạ item_id -> chế độ (mở sau khi chấm)
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from qa import ai, benchmark, rag  # noqa: E402

OUT = benchmark.BENCH_DIR
CACHE = OUT / "human_cache"
MODES = ("template", "ai_nokb", "ai_kb")
FAMILIES = [f for f in benchmark.FAMILIES if f != "clean"]


def _pick_cases() -> list[dict]:
    cases = benchmark.load_cases("dev")
    picked: list[dict] = []
    for family in FAMILIES:
        picked.extend([c for c in cases if c["family"] == family][:2])
    extras = [c for c in cases
              if c["family"] in {"key_fuzzy", "unit_geo_row"}
              and c not in picked]
    picked.extend(extras[:2])
    return picked[:20]


def _primary_issue(spec: dict):
    result = benchmark.detect_case(spec)
    for issue in result.issues:
        if issue.type in spec["expected"]:
            return issue
    return result.issues[0] if result.issues else None


def _ai_text(issue, use_kb: bool) -> str:
    config = ai.AIConfig.from_env()
    kb = {issue.id: rag.retrieve_for_issue(issue, k=2)} if use_kb else {}
    key = ai.prompt_hash([issue], [], kb, config.model)
    path = CACHE / f"{key[:20]}.json"
    if path.exists():
        raw = json.loads(path.read_text(encoding="utf-8"))
    else:
        result = ai.review([issue], [], kb, config=config)
        if result.status != "ok":
            return f"(AI không chạy được: {'; '.join(result.errors[:1])})"
        CACHE.mkdir(parents=True, exist_ok=True)
        raw = result.reviews.get(issue.id, {})
        path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    text = raw.get("rationale", "").strip()
    return text or "(AI xác nhận nhưng không nêu lý do)"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()

    picked = _pick_cases()
    if args.limit:
        picked = picked[:args.limit]
    rng = random.Random(2026)
    rows: list[dict] = []
    key: dict[str, dict] = {}

    for spec in picked:
        issue = _primary_issue(spec)
        if issue is None:
            continue
        texts = {
            "template": f"{issue.explanation} Gợi ý: {issue.suggestion}",
            "ai_nokb": _ai_text(issue, use_kb=False),
            "ai_kb": _ai_text(issue, use_kb=True),
        }
        modes = list(MODES)
        rng.shuffle(modes)
        for position, mode in enumerate(modes):
            item_id = f"{spec['case_id']}-{position + 1}"
            key[item_id] = {"case_id": spec["case_id"], "mode": mode,
                            "issue_id": issue.id, "issue_type": issue.type}
            rows.append({
                "item_id": item_id,
                "case_id": spec["case_id"],
                "loai_loi": issue.type,
                "cau_hoi": "Câu giải thích có dựa trên bằng chứng, nêu rõ nguồn/quy "
                           "tắc/hàng gốc và đủ cụ thể?",
                "giai_thich": texts[mode],
                "diem_grounded_1_5": "",
                "diem_neu_nguon_quy_tac_hang_1_5": "",
                "diem_cu_the_1_5": "",
                "diem_khong_claim_bua_1_5": "",
                "ghi_chu": "",
            })
            if mode == "template":
                # Template không nêu KB; chấm công bằng theo cùng rubric.
                rows[-1]["giai_thich"] = texts[mode]

    rng.shuffle(rows)
    OUT.mkdir(exist_ok=True)
    csv_path = OUT / "human_eval_blind.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (OUT / "human_eval_key.json").write_text(
        json.dumps(key, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{len(rows)} dòng -> {csv_path.relative_to(ROOT)}")
    print(f"key -> {(OUT / 'human_eval_key.json').relative_to(ROOT)}")
    print("Mở CSV, chấm 4 cột điểm 1–5, không mở key trước khi chấm xong.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
