"""Tải dữ liệu UN SDG và World Bank, ghi CSV chuẩn hóa nhẹ + manifest.

Chạy:
    python scripts/fetch_data.py            # tải mới, ghi đè snapshot
    python scripts/fetch_data.py --check    # chỉ kiểm tra snapshot + SHA-256

Dữ liệu đã tải sẵn nằm trong data/raw/ để demo không cần mạng.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import pycountry
import requests
import yaml

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
CONFIG_PATH = ROOT / "config" / "sources.yaml"
MANIFEST_PATH = RAW_DIR / "manifest.json"
USER_AGENT = "sdg-dq/0.1 (do an mon hoc)"

# Console Windows mặc định cp1252; in tiếng Việt cần UTF-8.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def load_config() -> dict:
    with CONFIG_PATH.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def http_json(session: requests.Session, url: str, params: dict, retries: int = 12) -> dict:
    """GET JSON có thử lại cho lỗi mạng/429/5xx của hai API công khai."""
    last_error: Exception | None = None
    for attempt in range(retries):
        try:
            resp = session.get(url, params=params, timeout=120)
            if resp.status_code in (429, 500, 502, 503, 504):
                raise RuntimeError(f"HTTP {resp.status_code}")
            resp.raise_for_status()
            return resp.json()
        except Exception as exc:  # noqa: BLE001 - cần thử lại mọi lỗi tạm thời
            last_error = exc
            wait = min(45, 4 * (attempt + 2))
            print(f"  lỗi tạm thời ({exc}); thử lại sau {wait}s", file=sys.stderr)
            time.sleep(wait)
    raise RuntimeError(f"Không tải được {url}: {last_error}")


def m49_to_iso3(code: object) -> str | None:
    """M49 -> ISO3. '4' và '004' đều ra AFG; mã không phải quốc gia trả None."""
    numeric = str(code).strip().zfill(3)
    try:
        country = pycountry.countries.get(numeric=numeric)
    except (KeyError, LookupError):
        return None
    return country.alpha_3 if country else None


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def dimension_summary(rows: list[dict]) -> dict[str, dict[str, int]]:
    """Đếm mọi giá trị thực tế của từng chiều phân tổ trước khi lọc."""
    counters: dict[str, Counter] = {}
    for row in rows:
        for key, value in (row.get("dimensions") or {}).items():
            counters.setdefault(key, Counter())[str(value)] += 1
    return {key: dict(counter.most_common()) for key, counter in counters.items()}


def fetch_un_series(session: requests.Session, cfg: dict, series_code: str) -> tuple[list[dict], dict]:
    un_cfg = cfg["sources"]["un_sdg"]
    series_cfg = un_cfg["series"][series_code]
    params = {"seriesCode": series_code, "pageSize": un_cfg["page_size"], "page": 1}
    raw_rows: list[dict] = []
    while True:
        payload = http_json(session, un_cfg["base_url"], params)
        raw_rows.extend(payload["data"])
        if int(params["page"]) >= int(payload["totalPages"]):
            break
        params["page"] += 1

    dims = dimension_summary(raw_rows)
    print(f"  chiều phân tổ thực tế ({series_code}): {json.dumps(dims, ensure_ascii=False)}")

    overall = series_cfg.get("overall_dimensions") or {}
    selected = [
        row for row in raw_rows
        if all((row.get("dimensions") or {}).get(key) == value for key, value in overall.items())
    ]
    print(f"  {len(raw_rows)} dòng tải về, {len(selected)} dòng ở mức tổng {overall}")

    out_rows: list[dict] = []
    unmapped: Counter = Counter()
    for row in selected:
        code = str(row.get("geoAreaCode", "")).strip()
        iso3 = m49_to_iso3(code)
        if not iso3:
            unmapped[f"{code} | {row.get('geoAreaName', '')}"] += 1
            continue
        attrs = row.get("attributes") or {}
        out_rows.append({
            "series": series_code,
            "indicator": series_cfg["indicator"],
            "geoAreaCode": code.zfill(3) if code.isdigit() else code,
            "geoAreaName": row.get("geoAreaName", ""),
            "year": int(float(row["timePeriodStart"])),
            "value": row.get("value", ""),
            "unit": attrs.get("Units") or series_cfg["unit"],
            "dimensions": json.dumps(row.get("dimensions") or {}, sort_keys=True, ensure_ascii=False),
        })

    out_rows.sort(key=lambda r: (r["geoAreaCode"], r["year"], r["dimensions"]))
    file_name = un_cfg["file_pattern"].format(series_lower=series_code.lower())
    path = RAW_DIR / file_name
    write_csv(path, list(out_rows[0].keys()), out_rows)

    info = {
        "source": "un_sdg",
        "url": un_cfg["base_url"],
        "params": {"seriesCode": series_code, "pageSize": un_cfg["page_size"]},
        "fetched_at": now_utc(),
        "file": f"data/raw/{file_name}",
        "sha256": sha256_file(path),
        "rows": len(out_rows),
        "rows_fetched": len(raw_rows),
        "entities": len({r["geoAreaCode"] for r in out_rows}),
        "years": sorted({r["year"] for r in out_rows}),
        "dimension_values": dims,
        "overall_dimensions": overall,
        "unit": series_cfg["unit"],
        "unmapped_or_aggregate_codes": dict(unmapped.most_common()),
    }
    return out_rows, info


def fetch_wb_countries(session: requests.Session, cfg: dict) -> dict[str, dict]:
    wb_cfg = cfg["sources"]["world_bank"]
    meta: dict[str, dict] = {}
    page = 1
    while True:
        payload = http_json(session, wb_cfg["country_list_url"], {
            "format": "json",
            "per_page": wb_cfg["country_list_per_page"],
            "page": page,
        })
        header, rows = payload[0], payload[1]
        for row in rows:
            info = {
                "name": row["name"],
                "region": (row.get("region") or {}).get("value", ""),
            }
            meta[row["id"]] = info
            if row.get("iso2Code"):
                meta[row["iso2Code"]] = info
        if page >= int(header["pages"]):
            break
        page += 1
    return meta


def fetch_wb_indicator(
    session: requests.Session, cfg: dict, indicator_code: str, countries: dict[str, dict]
) -> tuple[list[dict], dict]:
    wb_cfg = cfg["sources"]["world_bank"]
    ind_cfg = wb_cfg["indicators"][indicator_code]
    url = f"{wb_cfg['api_base']}/country/all/indicator/{indicator_code}"
    params = {
        "format": "json",
        "date": wb_cfg["date_range"],
        "per_page": wb_cfg["per_page"],
        "source": wb_cfg["source_id"],
        "page": 1,
    }
    raw_rows: list[dict] = []
    while True:
        payload = http_json(session, url, params)
        header, rows = payload[0], payload[1]
        raw_rows.extend(rows)
        if int(params["page"]) >= int(header["pages"]):
            break
        params["page"] += 1

    out_rows: list[dict] = []
    aggregates: Counter = Counter()
    unknown_codes: Counter = Counter()
    for row in raw_rows:
        iso3 = (row.get("countryiso3code") or "").strip().upper()
        country_id = (row.get("country") or {}).get("id", "")
        meta = countries.get(country_id) or countries.get(iso3)
        label = f"{country_id or iso3 or '?'} | {row.get('country', {}).get('value', '')}"
        if meta and meta["region"] == wb_cfg["aggregate_region"]:
            aggregates[label] += 1
            continue
        if not iso3:
            # Nhóm thu nhập/khu vực không có ISO3: coi là tổng hợp, không đưa vào so sánh.
            aggregates[label] += 1
            continue
        if not meta:
            unknown_codes[label] += 1
        out_rows.append({
            "indicator_code": indicator_code,
            "indicator_name": row.get("indicator", {}).get("value", ""),
            "countryiso3code": iso3,
            "country_name": row.get("country", {}).get("value", ""),
            "year": int(row["date"]),
            "value": "" if row.get("value") is None else row["value"],
            "unit": ind_cfg["unit"],
        })

    out_rows.sort(key=lambda r: (r["countryiso3code"], r["year"]))
    file_name = wb_cfg["file_pattern"].format(indicator_lower=indicator_code.lower().replace(".", "_"))
    path = RAW_DIR / file_name
    write_csv(path, list(out_rows[0].keys()), out_rows)

    info = {
        "source": "world_bank",
        "url": url,
        "params": {"date": wb_cfg["date_range"], "source": wb_cfg["source_id"]},
        "fetched_at": now_utc(),
        "file": f"data/raw/{file_name}",
        "sha256": sha256_file(path),
        "rows": len(out_rows),
        "rows_fetched": len(raw_rows),
        "entities": len({r["countryiso3code"] for r in out_rows}),
        "years": sorted({r["year"] for r in out_rows}),
        "rows_without_value": sum(1 for r in out_rows if r["value"] == ""),
        "aggregates_removed": dict(aggregates.most_common()),
        "codes_not_in_country_list": dict(unknown_codes.most_common()),
        "unit": ind_cfg["unit"],
        "unit_label_vi": ind_cfg["unit_label_vi"],
    }
    return out_rows, info


def print_summary(label: str, rows: list[dict], info: dict) -> None:
    places = len({r.get("iso3") or r.get("countryiso3code") or r.get("geoAreaCode") for r in rows})
    years = [r["year"] for r in rows]
    print(f"[{label}] {info['rows']} hàng, {places} địa phương, "
          f"{min(years)}-{max(years)}, SHA-256 {info['sha256'][:12]}…")
    unmapped = info.get("unmapped_or_aggregate_codes") or {}
    if unmapped:
        preview = ", ".join(f"{code} ({n})" for code, n in list(unmapped.items())[:5])
        print(f"  {len(unmapped)} mã không ánh xạ/tổng hợp, ví dụ: {preview}")
    aggregates = info.get("aggregates_removed") or {}
    if aggregates:
        print(f"  {len(aggregates)} tổng hợp khu vực/thu nhập đã loại")


def main() -> int:
    parser = argparse.ArgumentParser(description="Tải dữ liệu SDG 17 từ UN và World Bank")
    parser.add_argument("--check", action="store_true", help="chỉ kiểm tra snapshot và SHA-256")
    parser.add_argument("--refresh", action="store_true", help="tải lại cả khi snapshot đã có")
    args = parser.parse_args()

    cfg = load_config()
    if args.check:
        return check_snapshot()

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    print("Bắt đầu tải dữ liệu…")
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    manifest: dict = {"version": cfg["version"], "generated_at": now_utc(), "sources": {}}
    if MANIFEST_PATH.exists() and not args.refresh:
        manifest["sources"] = json.loads(MANIFEST_PATH.read_text(encoding="utf-8")).get("sources", {})
    countries = fetch_wb_countries(session, cfg)

    for pair_id, pair in cfg["pairs"].items():
        for side in ("a", "b"):
            spec = pair[side]
            key = f"{spec['source']}:{spec.get('series') or spec['indicator']}"
            old = manifest["sources"].get(key)
            if old and snapshot_ok(old):
                print(f"[{pair_id}-{side}] dùng snapshot có sẵn: {old['file']}")
                continue
            if spec["source"] == "un_sdg":
                rows, info = fetch_un_series(session, cfg, spec["series"])
                print_summary(f"{pair_id}-{side} UN {spec['series']}", rows, info)
            else:
                rows, info = fetch_wb_indicator(session, cfg, spec["indicator"], countries)
                print_summary(f"{pair_id}-{side} WB {spec['indicator']}", rows, info)
            info["pair"] = pair_id
            info["side"] = side
            manifest["sources"][key] = info
            write_manifest(manifest)

    manifest["pairs"] = cfg["pairs"]
    manifest["notes"] = [
        "Hai nguồn Internet/băng rộng đều do ITU cung cấp nên không độc lập; khớp nhau không chứng minh dữ liệu đúng.",
        "World Bank cần tham số source=2, nếu không API trả 502/503 cho IT.NET.BBND.",
        "Dòng World Bank có value=null được giữ trong CSV raw và coi là thiếu khi kiểm tra kỳ.",
        "Mã M49 không ánh xạ được qua pycountry chủ yếu là tổng hợp khu vực/thế giới; danh sách nằm trong từng nguồn.",
    ]
    write_manifest(manifest)
    print(f"Đã ghi manifest: {MANIFEST_PATH.relative_to(ROOT)}")
    return 0


def snapshot_ok(info: dict) -> bool:
    path = ROOT / info.get("file", "")
    return path.exists() and sha256_file(path) == info.get("sha256")


def write_manifest(manifest: dict) -> None:
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def check_snapshot() -> int:
    if not MANIFEST_PATH.exists():
        print("Không tìm thấy manifest. Chạy không có --check để tải dữ liệu.", file=sys.stderr)
        return 1
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    failed = False
    for key, info in manifest["sources"].items():
        path = ROOT / info["file"]
        if not path.exists():
            print(f"[THIẾU] {key}: {info['file']}")
            failed = True
            continue
        actual = sha256_file(path)
        with path.open(encoding="utf-8", newline="") as f:
            rows = sum(1 for _ in csv.DictReader(f))
        ok = actual == info["sha256"] and rows == info["rows"]
        print(f"[{'OK' if ok else 'SAI'}] {key}: {rows} hàng, sha {actual[:12]}…")
        failed = failed or not ok
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
