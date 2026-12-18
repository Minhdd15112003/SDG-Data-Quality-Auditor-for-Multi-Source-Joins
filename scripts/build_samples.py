"""Tạo 4 CSV mẫu UI từ snapshot đầy đủ trong data/raw/.

Mỗi file mẫu giữ trọn mọi năm của các quốc gia được chọn, có mặt ở cả hai nguồn,
và không vượt trần số dòng: pair1 ≤ 50 dòng/file, pair2 ≤ 100 dòng/file.
Snapshot data/raw/ giữ nguyên cho đánh giá Responsible AI.

Chạy: python scripts/build_samples.py
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.fetch_data import m49_to_iso3, now_utc, sha256_file, write_csv  # noqa: E402

RAW_DIR = ROOT / "data" / "raw"
SAMPLES_DIR = ROOT / "data" / "samples"
CONFIG_PATH = ROOT / "config" / "sources.yaml"
RAW_MANIFEST_PATH = RAW_DIR / "manifest.json"
SAMPLES_MANIFEST_PATH = SAMPLES_DIR / "manifest.json"

ROW_CAPS = {"pair1": 50, "pair2": 100}
# Chọn có chủ đích để mẫu trải nhiều châu lục và nhiều kiểu chất lượng dữ liệu:
# pair1: châu Âu (BLR: thiếu năm + lệch giá trị), châu Á (TLS: chuỗi ngắn),
#        châu Phi (SDN: thưa + thiếu WB), châu Mỹ (CUW: đảo nhỏ, rất ít năm).
# pair2: châu Phi (NGA), châu Mỹ (ARG), châu Á (IND), châu Âu (UKR), châu Đại Dương (PLW).
SAMPLE_COUNTRIES = {
    "pair1": ("BLR", "TLS", "SDN", "CUW"),
    "pair2": ("NGA", "ARG", "IND", "UKR", "PLW"),
}


def _iso3(source: str, row: dict) -> str | None:
    if source == "un_sdg":
        return m49_to_iso3(row.get("geoAreaCode", ""))
    code = (row.get("countryiso3code") or "").strip().upper()
    return code or None


def _read_csv(path: Path) -> tuple[list[str], list[dict]]:
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        return list(reader.fieldnames or []), list(reader)


def build_samples() -> dict:
    cfg = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    raw_manifest = json.loads(RAW_MANIFEST_PATH.read_text(encoding="utf-8"))
    SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
    manifest: dict = {
        "version": cfg.get("version", 1),
        "generated_at": now_utc(),
        "source_manifest": "data/raw/manifest.json",
        "note": "Bản cắt mẫu cho giao diện demo; đánh giá Responsible AI dùng đầy đủ data/raw/.",
        "pairs": {},
        "sources": {},
    }
    for pair_id, pair in cfg["pairs"].items():
        if pair_id not in ROW_CAPS or pair_id not in SAMPLE_COUNTRIES:
            continue
        selected = list(SAMPLE_COUNTRIES[pair_id])
        if len(set(selected)) != len(selected):
            raise ValueError(f"{pair_id}: mã quốc gia bị lặp")
        cap = ROW_CAPS[pair_id]
        pair_info: dict = {"countries": selected, "max_rows_per_file": cap, "sides": {}}
        side_data: list[tuple[str, dict, list[dict], list[str]]] = []
        for side in ("a", "b"):
            spec = pair[side]
            source = spec["source"]
            key = f"{source}:{spec.get('series') or spec['indicator']}"
            raw_info = raw_manifest["sources"][key]
            raw_path = ROOT / raw_info["file"]
            fieldnames, rows = _read_csv(raw_path)
            available = {iso for row in rows if (iso := _iso3(source, row))}
            missing = [iso for iso in selected if iso not in available]
            if missing:
                raise ValueError(f"{pair_id}-{side}: không có quốc gia {missing}")
            kept = [row for row in rows if _iso3(source, row) in set(selected)]
            if len(kept) > cap:
                raise ValueError(f"{pair_id}-{side}: {len(kept)} dòng vượt trần {cap}")
            side_data.append((side, raw_info, kept, fieldnames))

        sets = [
            {_iso3(pair[side]["source"], row) for row in kept}
            for side, _, kept, _ in side_data
        ]
        if sets[0] != sets[1] or not sets[0]:
            raise ValueError(f"{pair_id}: hai nguồn không khớp tập quốc gia")

        for side, raw_info, kept, fieldnames in side_data:
            spec = pair[side]
            filename = Path(raw_info["file"]).name
            out_path = SAMPLES_DIR / filename
            write_csv(out_path, fieldnames, kept)
            key = f"{spec['source']}:{spec.get('series') or spec['indicator']}"
            source = spec["source"]
            info = dict(raw_info)
            code_col = "geoAreaCode" if source == "un_sdg" else "countryiso3code"
            info.update({
                "file": f"data/samples/{filename}",
                "sha256": sha256_file(out_path),
                "rows": len(kept),
                "entities": len({row[code_col] for row in kept}),
                "years": sorted({int(row["year"]) for row in kept}),
                "sample_of": raw_info["file"],
                "sample_countries": list(SAMPLE_COUNTRIES[pair_id]),
            })
            manifest["sources"][key] = info
            pair_info["sides"][side] = {
                "file": info["file"], "rows": info["rows"], "sha256": info["sha256"],
            }
        manifest["pairs"][pair_id] = pair_info

    SAMPLES_MANIFEST_PATH.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )
    return manifest


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    manifest = build_samples()
    for pair_id, info in manifest["pairs"].items():
        sides = info["sides"]
        print(f"[{pair_id}] {info['countries']}: "
              f"A {sides['a']['rows']} dòng, B {sides['b']['rows']} dòng (trần {info['max_rows_per_file']}/file)")
    print(f"Đã ghi {SAMPLES_MANIFEST_PATH.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
