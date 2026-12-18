"""Phát hiện lỗi bằng AI trên dữ liệu thô; quy tắc chỉ là phương án dự phòng.

AI nhận dữ liệu đã ánh xạ (giữ nguyên giá trị gốc và source_row), tự chọn
loại cảnh báo trong danh mục config/rules.yaml và mức độ BLOCK/REVIEW/INFO.
Hệ thống chỉ kiểm tra schema, tham chiếu hàng, enum và dựng lại các trường kỹ thuật.
Nếu bất kỳ lô nào lỗi hoặc trả về cảnh báo không hợp lệ, toàn bộ lần chạy dùng
bộ quy tắc dự phòng, không trộn cảnh báo AI và quy tắc.
"""

from __future__ import annotations

import hashlib
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

import pandas as pd
import pycountry

from src import ai
from src.keys import SPECIAL_ISO3, normalize_code
from src.merge import outer_join
from src.rules import apply_quality_flags, detect_all, finalize_alerts

ROOT = Path(__file__).resolve().parents[1]
DECISIONS_DIR = ROOT / "reports" / "ai_decisions"

CHUNK_ENTITY_COUNT = 10
# Gửi tối đa ~20 dòng (A+B) mỗi lần gọi AI; một địa phương luôn nằm trọn trong một lô.
CHUNK_MAX_ROWS = 20
CHUNK_MAX_WORKERS = 4
ROW_COLUMNS = [
    "source_row", "entity_code", "entity_name", "year",
    "value", "unit", "indicator", "dimensions",
]
TABLE_RULES = {"SCHEMA_COLUMN", "UNIT_DECLARED_MISMATCH"}
SEVERITY_ORDER = {"INFO": 0, "REVIEW": 1, "BLOCK": 2}

SYSTEM_DETECT = (
    "Bạn là chuyên gia kiểm tra chất lượng dữ liệu SDG 17. Bạn nhận dữ liệu thô của hai bảng A và B "
    "(đã ánh xạ cột, giữ nguyên giá trị gốc) và danh mục loại cảnh báo. Hãy tự phát hiện lỗi dữ liệu "
    "khi ghép hai bảng. Chỉ dùng rule_id trong danh mục, tự chọn severity BLOCK/REVIEW/INFO. "
    "Mọi cảnh báo mức dòng phải dẫn source_row có thật trong rows; không bịa hàng hay số liệu. "
    "Cảnh báo mức bảng/cột để rows rỗng và ghi side là bảng A hoặc B chứa vấn đề. "
    "Viết reason bằng tiếng Việt, ngắn gọn, "
    "nêu số liệu/địa phương/năm và lý do chọn mức độ. Trả về JSON đúng schema."
)


class DecisionStore:
    """Lưu quyết định AI theo hash lô để tái lập đánh giá theo seed."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.data: dict = {"version": 1, "complete": False, "chunks": {}}
        if self.path.exists():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict) and isinstance(loaded.get("chunks"), dict):
                    self.data = {
                        "version": loaded.get("version", 1),
                        "complete": bool(loaded.get("complete", False)),
                        "chunks": loaded["chunks"],
                    }
            except (json.JSONDecodeError, OSError):
                self.data = {"version": 1, "complete": False, "chunks": {}}

    def get(self, key: str) -> dict | None:
        entry = self.data["chunks"].get(key)
        return dict(entry) if isinstance(entry, dict) else None

    def put_many(self, entries: dict[str, dict]) -> None:
        if not entries:
            return
        self.data["chunks"].update(entries)
        self.data["complete"] = False
        self._save()

    def drop(self, keys: list[str]) -> None:
        changed = False
        for key in keys:
            if self.data["chunks"].pop(key, None) is not None:
                changed = True
        if changed:
            self.data["complete"] = False
            self._save()

    def mark_complete(self) -> None:
        self.data["complete"] = True
        self._save()

    def _save(self) -> None:
        ai._atomic_write_json(self.path, self.data)


def _py(value: object) -> object:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if hasattr(value, "item"):
        try:
            return value.item()
        except (ValueError, AttributeError):
            pass
    return value


def _text(value: object) -> str:
    value = _py(value)
    return "" if value is None else str(value)


@lru_cache(maxsize=256)
def _country_reference(needed: tuple[str, ...] | None = None) -> str:
    items = []
    for country in pycountry.countries:
        items.append(
            f"{country.alpha_3}|{getattr(country, 'numeric', '')}|"
            f"{getattr(country, 'alpha_2', '')}|{country.name}"
        )
    if not any(x.startswith("XKX|") for x in items):
        items.append("XKX|383|XK|Kosovo")
    items = sorted(set(items))
    if needed is None:
        return "; ".join(items)
    needed_set = set(needed)
    needed_lower = {x.lower() for x in needed}
    filtered = [x for x in items if x.split("|")[0].lower() in needed_lower]
    if needed_set & SPECIAL_ISO3:
        filtered.append("XKX|383|XK|Kosovo")
    return "; ".join(filtered) if filtered else "; ".join(items)


@lru_cache(maxsize=1)
def _valid_iso3() -> frozenset[str]:
    return frozenset({c.alpha_3 for c in pycountry.countries} | SPECIAL_ISO3)


def _raw_row_array(raw_row: pd.Series, fallback: pd.Series | None = None) -> list:
    def pick(*keys: str) -> str:
        for key in keys:
            if key in raw_row and _text(raw_row.get(key)) != "":
                return _text(raw_row.get(key))
        if fallback is not None:
            for key in keys:
                if key in fallback and _text(fallback.get(key)) != "":
                    return _text(fallback.get(key))
        return ""

    return [
        int(raw_row.get("source_row")),
        pick("entity_code_raw"),
        pick("entity_name_raw"),
        pick("year_raw"),
        pick("value_raw"),
        pick("unit_raw", "unit"),
        pick("indicator_raw", "indicator"),
        pick("dimensions_raw", "dimensions"),
    ]


def _build_chunks(work_a: pd.DataFrame, work_b: pd.DataFrame,
                  raw_a: pd.DataFrame, raw_b: pd.DataFrame) -> list[dict]:
    """Chia theo địa phương, giữ đủ hai nguồn và mọi năm của địa phương trong lô."""
    groups: dict[str, dict[str, list]] = {}
    for side, work, raw in (("A", work_a, raw_a), ("B", work_b, raw_b)):
        raw_by_row = {int(row["source_row"]): row for _, row in raw.iterrows()}
        for _, norm_row in work.iterrows():
            source_row = int(norm_row["source_row"])
            raw_row = raw_by_row.get(source_row)
            if raw_row is None:
                raw_row = norm_row
            iso3 = _text(norm_row.get("iso3"))
            if iso3:
                entity = iso3
            else:
                code = _text(raw_row.get("entity_code_raw")) or _text(norm_row.get("entity_code_raw"))
                name = _text(raw_row.get("entity_name_raw")) or _text(norm_row.get("entity_name_raw"))
                entity = f"~{code}|{name}"
            bucket = groups.setdefault(entity, {"A": [], "B": []})
            bucket[side].append(_raw_row_array(raw_row, norm_row))

    chunks: list[dict] = []
    current: dict[str, dict[str, list]] = {}
    row_count = 0

    def flush() -> None:
        nonlocal current, row_count
        if current:
            iso3s = {key for key in current if not key.startswith("~")}
            chunks.append({
                "entities": sorted(current),
                "iso3s": sorted(iso3s),
                "A": [row for key in sorted(current) for row in current[key]["A"]],
                "B": [row for key in sorted(current) for row in current[key]["B"]],
            })
            current = {}
            row_count = 0

    for entity in sorted(groups):
        bucket = groups[entity]
        bucket_rows = len(bucket["A"]) + len(bucket["B"])
        if current and (len(current) >= CHUNK_ENTITY_COUNT or row_count + bucket_rows > CHUNK_MAX_ROWS):
            flush()
        current[entity] = bucket
        row_count += bucket_rows
    flush()
    return chunks


def _detect_schema(rules: dict) -> dict:
    rule_ids = sorted((rules.get("descriptions") or {}).keys())
    row_ref = {
        "type": "object",
        "properties": {
            "side": {"type": "string", "enum": ["A", "B"]},
            "source_row": {"type": "integer"},
        },
        "required": ["side", "source_row"],
        "additionalProperties": False,
    }
    alert_item = {
        "type": "object",
        "properties": {
            "rule_id": {"type": "string", "enum": rule_ids},
            "severity": {"type": "string", "enum": list(ai.ALLOWED_SEVERITIES)},
            "side": {"type": ["string", "null"], "enum": ["A", "B", None]},
            "rows": {"type": "array", "items": row_ref},
            "reason": {"type": "string"},
        },
        "required": ["rule_id", "severity", "side", "rows", "reason"],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {"alerts": {"type": "array", "items": alert_item}},
        "required": ["alerts"],
        "additionalProperties": False,
    }


def _chunk_key(payload: dict, rules: dict, model: str) -> str:
    material = json.dumps(
        {"payload": payload, "rules": rules, "model": model, "prompt_version": ai.PROMPT_VERSION},
        sort_keys=True, ensure_ascii=False, default=str,
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def _build_payload(chunk: dict, rules: dict, *,
                   mapping_confirmed: bool, schema_issues: list[dict] | None,
                   files: dict[str, str]) -> dict:
    catalog = [
        {
            "rule_id": rule_id,
            "description": description,
            "default_severity": (rules.get("severities") or {}).get(rule_id),
            "group": (rules.get("groups") or {}).get(rule_id),
        }
        for rule_id, description in sorted((rules.get("descriptions") or {}).items())
    ]
    return {
        "rules_version": rules.get("version"),
        "allowed_rule_ids": [c["rule_id"] for c in catalog],
        "rule_catalog": catalog,
        "thresholds": rules.get("thresholds") or {},
        "files": files,
        "mapping_confirmed": mapping_confirmed,
        "schema_issues": schema_issues or [],
        "country_reference": _country_reference(tuple(sorted(set(chunk.get("iso3s") or []))) or None),
        "row_columns": ROW_COLUMNS,
        "rows_explained": "Mỗi phần tử trong rows.A/rows.B là mảng theo đúng thứ tự row_columns; "
                          "rows chỉ chứa các địa phương trong chunk_entities.",
        "chunk_entities": chunk["entities"],
        "rows": {"A": chunk["A"], "B": chunk["B"]},
        "severity_guide": {
            "BLOCK": "Lỗi chặn ghép/so sánh hoặc sai khóa nghiêm trọng",
            "REVIEW": "Lỗi cần người kiểm tra đối chiếu",
            "INFO": "Khác biệt định dạng nhỏ, không chặn xử lý",
        },
        "instructions": [
            "Chỉ dùng rule_id có trong allowed_rule_ids; không tạo loại mới.",
            "Tự chọn severity BLOCK/REVIEW/INFO theo tác động thực tế, không bắt buộc theo default_severity.",
            "Mỗi cảnh báo mức dòng phải có ít nhất một phần tử rows trỏ đúng source_row và side trong dữ liệu của lô này.",
            "Cảnh báo mức bảng/cột (SCHEMA_COLUMN, UNIT_DECLARED_MISMATCH) có thể để rows rỗng và dùng side để chỉ bảng A hoặc B chứa vấn đề.",
            "Không điền iso3/year/source_file; hệ thống tự dựng các trường này từ rows và schema_issues.",
            "Kiểm tra mọi năm có trong dữ liệu: thiếu năm/khoảng trống năm, trùng khóa, mã và tên địa phương, định dạng mã, đổi bậc đơn vị, lệch giá trị lớn, đơn vị khai báo khác nhau, cột thiếu/chưa xác nhận.",
            "Không suy đoán dữ liệu ngoài payload; không bịa hàng, không sửa dữ liệu, không đề xuất sửa số liệu.",
            "Nếu không có lỗi trong lô, trả về alerts rỗng.",
        ],
    }


def _normalize_iso3(value: object) -> str | None:
    text = _text(value).strip().upper()
    if not text or text in ("NULL", "NONE", "N/A"):
        return None
    if text in _valid_iso3():
        return text
    if text.isdigit():
        iso = normalize_code(text, "m49").iso3
        if iso:
            return iso
    return normalize_code(text, "iso3").iso3


def _to_year(value: object) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if 1000 <= number <= 3000 else None


def _match_source_file(value: object, files: dict[str, str]) -> str | None:
    text = _text(value).strip()
    if not text:
        return None
    base = Path(text).name
    for file_value in files.values():
        if text == file_value or base == Path(file_value).name:
            return file_value
    return None


def _dedupe_alerts(alerts: list[dict]) -> tuple[list[dict], int]:
    deduped: dict[tuple, dict] = {}
    duplicates = 0
    for alert in alerts:
        rows_sig = tuple(sorted((r["source_id"], r["source_row"]) for r in alert["raw_rows"]))
        signature = (alert["rule_id"], alert["iso3"], alert["year"], alert["source_file"], rows_sig)
        existing = deduped.get(signature)
        if existing is None:
            deduped[signature] = alert
            continue
        duplicates += 1
        if SEVERITY_ORDER[alert["severity"]] > SEVERITY_ORDER[existing["severity"]]:
            deduped[signature] = alert
    return list(deduped.values()), duplicates


def _validate_alerts(raw_alerts: list[dict], rules: dict, *,
                     schema_issues: list[dict] | None, files: dict[str, str],
                     allowed_rows: dict[str, set[int]],
                     norm_lookup: dict[str, dict[int, pd.Series]],
                     raw_lookup: dict[str, dict[int, pd.Series]],
                     indicators: list[str]) -> tuple[list[dict], int, int]:
    catalog = set((rules.get("descriptions") or {}).keys())
    severities = set(ai.ALLOWED_SEVERITIES)
    version = rules.get("version")
    model = ai.api_config()["model"]

    validated: list[dict] = []
    rejected = 0
    for item in raw_alerts:
        if not isinstance(item, dict):
            rejected += 1
            continue
        rule_id = _text(item.get("rule_id"))
        severity = _text(item.get("severity")).upper()
        reason = _text(item.get("reason")).strip()
        rows_in = item.get("rows")
        if (rule_id not in catalog or severity not in severities or not reason
                or not isinstance(rows_in, list)):
            rejected += 1
            continue

        raw_side = _text(item.get("side")).upper()
        if raw_side and raw_side not in ("A", "B"):
            rejected += 1
            continue

        refs = []
        ref_norms = []
        ref_raws = []
        valid_rows = True
        for ref in rows_in:
            if not isinstance(ref, dict):
                valid_rows = False
                break
            side = _text(ref.get("side")).upper()
            try:
                row_no = int(ref.get("source_row"))
            except (TypeError, ValueError):
                valid_rows = False
                break
            if side not in raw_lookup or row_no not in raw_lookup[side] or row_no not in norm_lookup[side]:
                valid_rows = False
                break
            if row_no not in allowed_rows[side]:
                valid_rows = False
                break
            raw_row = raw_lookup[side][row_no]
            norm_row = norm_lookup[side][row_no]
            refs.append({
                "source_id": side,
                "source_file": _text(raw_row.get("source_file")) or files[side],
                "source_row": row_no,
            })
            ref_raws.append((side, raw_row))
            ref_norms.append(norm_row)
        if not valid_rows:
            rejected += 1
            continue
        if not refs and rule_id not in TABLE_RULES:
            rejected += 1
            continue
        # Alert mức bảng không có rows: side do AI chỉ hoặc hệ thống suy từ schema_issues.
        side = raw_side or None
        if not refs and rule_id == "SCHEMA_COLUMN":
            matching = [
                issue for issue in (schema_issues or [])
                if not side or _text(issue.get("side")).upper() == side
            ]
            if not matching:
                rejected += 1
                continue
            if side is None:
                side = _text(matching[0].get("side")).upper()
            ai_file = _match_source_file(matching[0].get("source_file"), files)
        elif not refs:
            if side is None:
                rejected += 1
                continue
            ai_file = files.get(side)

        iso3 = _normalize_iso3(ref_norms[0].get("iso3")) if ref_norms else None
        year = _to_year(ref_norms[0].get("year")) if ref_norms else None

        if refs:
            source_file = refs[0]["source_file"]
            source_row = refs[0]["source_row"]
        else:
            source_file = ai_file
            source_row = None

        evidence: dict = {
            "ai_reason": reason,
            "decision_source": "ai",
            "ai_model": model,
            "ai_prompt_version": ai.PROMPT_VERSION,
        }
        if ref_raws:
            evidence["rows"] = [
                {
                    "side": side,
                    "source_row": int(raw_row.get("source_row")),
                    "entity_code_raw": _text(raw_row.get("entity_code_raw")),
                    "entity_name_raw": _text(raw_row.get("entity_name_raw")),
                    "year_raw": _text(raw_row.get("year_raw")),
                    "value_raw": _text(raw_row.get("value_raw")),
                    "unit": _text(raw_row.get("unit_raw")) or _text(raw_row.get("unit")),
                }
                for side, raw_row in ref_raws
            ]
            first_raw = ref_raws[0][1]
            evidence["entity_code_raw"] = _text(first_raw.get("entity_code_raw"))
            evidence["entity_name_raw"] = _text(first_raw.get("entity_name_raw"))
            if ref_norms:
                first_norm = ref_norms[0]
                evidence["indicator"] = _text(first_norm.get("indicator")) or None
                evidence["dimensions"] = _text(first_norm.get("dimensions")) or None
                evidence["code_scheme"] = _text(first_norm.get("code_scheme")) or None
        if rule_id == "UNIT_DECLARED_MISMATCH" and not refs:
            evidence["indicators"] = indicators
        if rule_id == "SCHEMA_COLUMN":
            matching = [
                issue for issue in (schema_issues or [])
                if (not side or _text(issue.get("side")).upper() == side)
                and (not source_file or _match_source_file(issue.get("source_file"), files) == source_file)
            ]
            if matching:
                evidence["side"] = matching[0].get("side")
                evidence["role"] = matching[0].get("role")
                evidence["missing"] = matching[0].get("missing", False)
            elif side:
                evidence["side"] = side

        validated.append({
            "alert_id": "",
            "rule_id": rule_id,
            "severity": severity,
            "iso3": iso3,
            "year": year,
            "source_file": source_file,
            "source_row": source_row,
            "raw_rows": refs,
            "evidence": evidence,
            "rule_version": version,
            "decision_source": "ai",
        })

    deduped_alerts, duplicates = _dedupe_alerts(validated)
    return deduped_alerts, rejected, duplicates


def _fallback_result(a, b, rules, *, mapping_confirmed,
                     schema_issues, meta, reason) -> dict:
    result = detect_all(
        a, b, rules,
        mapping_confirmed=mapping_confirmed, schema_issues=schema_issues,
    )
    for alert in result["alerts"]:
        alert["decision_source"] = "rule_fallback"
    result["detector_source"] = "rule_fallback"
    result["ai_meta"] = {**meta, "reason": reason}
    return result


def detect_with_ai(
    a: pd.DataFrame,
    b: pd.DataFrame,
    rules: dict,
    *,
    raw_a: pd.DataFrame | None = None,
    raw_b: pd.DataFrame | None = None,
    mapping_confirmed: bool = True,
    schema_issues: list[dict] | None = None,
    store_path: Path | None = None,
    use_ai: bool = True,
    disabled_reason: str | None = None,
    on_progress=None,
) -> dict:
    """Phát hiện lỗi: AI quyết định trên dữ liệu thô, quy tắc chỉ fallback khi AI lỗi.

    ``on_progress(done_chunks, total_chunks, done_rows, total_rows)`` được gọi khi
    bắt đầu và sau mỗi lô đã xử lý xong (live/cache/quyết định đã lưu).
    """
    raw_a = a if raw_a is None else raw_a
    raw_b = b if raw_b is None else raw_b
    model = ai.api_config()["model"]
    chunks = _build_chunks(a, b, raw_a, raw_b)
    total_chunks = len(chunks)
    total_rows = sum(len(chunk["A"]) + len(chunk["B"]) for chunk in chunks)
    done_chunks = 0
    done_rows = 0

    def report_progress() -> None:
        if on_progress is not None:
            on_progress(done_chunks, total_chunks, done_rows, total_rows)

    report_progress()
    files = {
        "A": _text(raw_a["source_file"].iloc[0]) if len(raw_a) else "A.csv",
        "B": _text(raw_b["source_file"].iloc[0]) if len(raw_b) else "B.csv",
    }
    meta: dict = {
        "model": model,
        "prompt_version": ai.PROMPT_VERSION,
        "chunks": len(chunks),
        "live": 0,
        "cache": 0,
        "recorded": 0,
        "rejected": 0,
        "deduped": 0,
    }
    fallback_reason: str | None = None
    store: DecisionStore | None = None

    if not use_ai:
        fallback_reason = disabled_reason or ("Không có API key" if not ai.available() else "AI bị tắt")
    elif store_path is None and not ai.available():
        fallback_reason = "Không có API key"
    else:
        store = DecisionStore(store_path) if store_path is not None else None
        cache = ai._read_cache() if store is None else {}
        detect_schema = _detect_schema(rules)
        norm_lookup = {
            "A": {int(row["source_row"]): row for _, row in a.iterrows()},
            "B": {int(row["source_row"]): row for _, row in b.iterrows()},
        }
        raw_lookup = {
            "A": {int(row["source_row"]): row for _, row in raw_a.iterrows()},
            "B": {int(row["source_row"]): row for _, row in raw_b.iterrows()},
        }
        indicators = sorted({
            _text(v) for v in list(a.get("indicator", [])) + list(b.get("indicator", [])) if _text(v)
        })
        tasks: list[dict] = []
        for chunk in chunks:
            payload = _build_payload(
                chunk, rules,
                mapping_confirmed=mapping_confirmed, schema_issues=schema_issues, files=files,
            )
            key = _chunk_key(payload, rules, model)
            origin = "live"
            entry = None
            if store is not None:
                entry = store.get(key)
                if entry is not None:
                    origin = "recorded"
            else:
                cached_entry = cache.get("detect:" + key)
                if isinstance(cached_entry, dict):
                    entry, origin = cached_entry, "cache"
            tasks.append({
                "key": key,
                "origin": origin,
                "entry": entry,
                "payload": payload,
                "rows": len(chunk["A"]) + len(chunk["B"]),
                "allowed_rows": {
                    "A": {int(row[0]) for row in chunk["A"]},
                    "B": {int(row[0]) for row in chunk["B"]},
                },
            })

        def run_chunk(item: dict) -> dict:
            origin = item["origin"]
            rows = item["rows"]

            def validate(alerts_value: list[dict]):
                return _validate_alerts(
                    alerts_value, rules, schema_issues=schema_issues, files=files,
                    allowed_rows=item["allowed_rows"], norm_lookup=norm_lookup,
                    raw_lookup=raw_lookup, indicators=indicators,
                )

            if origin == "live":
                if not ai.available():
                    return {"status": "error", "reason": "Không có API key", "rows": rows}
                try:
                    result = ai._call(
                        json.dumps(item["payload"], ensure_ascii=False, default=str),
                        SYSTEM_DETECT, "sdg_detection", detect_schema, timeout=90.0,
                    )
                    if not isinstance(result, dict) or not isinstance(result.get("alerts"), list):
                        raise ValueError("root schema")
                except Exception as exc:  # timeout, 429, JSON hỏng/cắt cụt đều fallback nguyên lần
                    return {
                        "status": "error", "origin": origin, "key": item["key"],
                        "reason": f"Lỗi AI ({type(exc).__name__})", "rows": rows,
                    }
                entry = {
                    "alerts": result["alerts"],
                    "meta": {
                        "model": model,
                        "prompt_version": ai.PROMPT_VERSION,
                        "at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
                    },
                }
            else:
                entry = item["entry"]
                if not isinstance(entry.get("alerts"), list):
                    return {
                        "status": "bad_store", "origin": origin, "key": item["key"],
                        "reason": "Quyết định AI đã lưu không đúng schema", "rows": rows,
                    }
            try:
                validated_chunk, rejected, duplicates_found = validate(entry["alerts"])
            except Exception as exc:  # noqa: BLE001 - mọi lỗi kiểm tra đều fallback nguyên lần
                return {
                    "status": "error", "origin": origin, "key": item["key"],
                    "reason": f"Lỗi kiểm tra quyết định AI ({type(exc).__name__})", "rows": rows,
                }
            return {
                "status": "ok" if rejected == 0 else "rejected",
                "origin": origin, "key": item["key"], "rows": rows,
                "validated": validated_chunk if rejected == 0 else [],
                "dup": duplicates_found, "rejected": rejected,
                "entry": entry if origin == "live" and rejected == 0 else None,
            }

        results_per_chunk: list[list[dict]] = [[] for _ in tasks]
        dup_per_chunk = [0] * len(tasks)
        live_updates: dict[str, dict] = {}
        cache_bad: list[str] = []
        store_bad: list[str] = []
        rejected_total = 0
        failure_reason: str | None = None

        def cache_bad_key(res: dict) -> str:
            return "detect:" + res["key"] if res.get("origin") == "cache" else res["key"]

        def handle_result(index: int, res: dict) -> bool:
            nonlocal done_chunks, done_rows, rejected_total, failure_reason
            status = res["status"]
            origin = res.get("origin")
            if status == "error":
                failure_reason = res["reason"]
                return False
            if status == "bad_store":
                (cache_bad if origin == "cache" else store_bad).append(cache_bad_key(res))
                failure_reason = res["reason"]
                return False
            meta[origin] += 1
            done_chunks += 1
            done_rows += res["rows"]
            report_progress()
            if status == "rejected":
                if origin == "cache":
                    cache_bad.append(cache_bad_key(res))
                elif origin == "recorded":
                    store_bad.append(res["key"])
                rejected_total = res["rejected"]
                failure_reason = f"AI trả về {rejected_total} cảnh báo không hợp lệ"
                return False
            results_per_chunk[index] = res["validated"]
            dup_per_chunk[index] = res["dup"]
            if res.get("entry") is not None:
                store_key = res["key"] if store is not None else "detect:" + res["key"]
                live_updates[store_key] = res["entry"]
            return True

        if tasks and CHUNK_MAX_WORKERS > 1:
            pool = ThreadPoolExecutor(max_workers=min(CHUNK_MAX_WORKERS, len(tasks)))
            try:
                futures = {pool.submit(run_chunk, item): i for i, item in enumerate(tasks)}
                for future in as_completed(futures):
                    if not handle_result(futures[future], future.result()):
                        break
            finally:
                pool.shutdown(wait=True, cancel_futures=True)
        else:
            for index, item in enumerate(tasks):
                if not handle_result(index, run_chunk(item)):
                    break

        if store is not None:
            store.drop(store_bad)
            store.put_many(live_updates)
        else:
            ai._delete_cache_keys(cache_bad)
            ai._update_cache(live_updates)
        if failure_reason is not None:
            fallback_reason = failure_reason
            if rejected_total:
                meta["rejected"] = rejected_total
        else:
            validated = [alert for chunk in results_per_chunk for alert in chunk]
            duplicates = sum(dup_per_chunk)
            if store is not None:
                store.mark_complete()

    if fallback_reason is not None:
        return _fallback_result(
            a, b, rules,
            mapping_confirmed=mapping_confirmed, schema_issues=schema_issues,
            meta=meta, reason=fallback_reason,
        )

    alerts, extra_duplicates = _dedupe_alerts(validated)
    meta["rejected"] = 0
    meta["deduped"] = duplicates + extra_duplicates

    merged, stats = outer_join(a, b)
    alerts = finalize_alerts(alerts, rules["version"])
    merged = apply_quality_flags(merged, alerts)

    blocked_indicators: set[str] = set()
    for alert in alerts:
        if alert["rule_id"] == "UNIT_DECLARED_MISMATCH":
            evidence = alert.get("evidence") or {}
            blocked_indicators.update(str(x) for x in (evidence.get("indicators") or []) if x)
            if evidence.get("indicator"):
                blocked_indicators.add(str(evidence["indicator"]))
    comparison_blocked = any(
        alert["rule_id"] in ("SCHEMA_COLUMN", "UNIT_DECLARED_MISMATCH") and alert["severity"] == "BLOCK"
        for alert in alerts
    )
    stats["comparison_blocked"] = bool(comparison_blocked)
    stats["blocked_indicators"] = sorted(blocked_indicators) if comparison_blocked else []
    counts = {sev: 0 for sev in ai.ALLOWED_SEVERITIES}
    for alert in alerts:
        counts[alert["severity"]] += 1
    stats["alerts_by_severity"] = counts
    stats["alert_count"] = len(alerts)
    stats["rules_version"] = rules["version"]
    return {
        "alerts": alerts,
        "merged": merged,
        "stats": stats,
        "rules_version": rules["version"],
        "detector_source": "ai",
        "ai_meta": meta,
    }
