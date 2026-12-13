"""Gợi ý ánh xạ cột và giải thích cảnh báo bằng SubQ.

AI không bao giờ tạo/sửa/xóa cảnh báo, không sửa dữ liệu và không duyệt thay người.
Mọi kết quả AI đều được kiểm tra lại; lỗi hoặc thiếu key thì dùng phương án dự phòng.
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from src.load import ROLES, _norm_header, suggest_mapping as synonym_mapping

ROOT = Path(__file__).resolve().parents[1]
CACHE_PATH = ROOT / "data" / "ai_cache.json"
PROMPT_VERSION = "1.0"

SYSTEM_MAPPING = (
    "Bạn là trợ lý ánh xạ cột dữ liệu. Chỉ gợi ý cột cho các vai trò được yêu cầu, "
    "chỉ dùng tên cột có trong danh sách. Không bịa tên cột. Trả về JSON đúng schema."
)
SYSTEM_EXPLAIN = (
    "Bạn là chuyên gia chất lượng dữ liệu SDG. Giải thích cảnh báo bằng tiếng Việt, "
    "chỉ dựa trên bằng chứng được cung cấp, không bịa số liệu, không đề xuất sửa dữ liệu. "
    "Trả về JSON đúng schema."
)

MAPPING_SCHEMA = {
    "type": "object",
    "properties": {
        "mapping": {
            "type": "object",
            "properties": {role: {"type": ["string", "null"]} for role in ROLES},
            "required": ROLES,
            "additionalProperties": False,
        },
        "notes": {"type": "string"},
    },
    "required": ["mapping", "notes"],
    "additionalProperties": False,
}

EXPLAIN_SCHEMA = {
    "type": "object",
    "properties": {
        "explanation": {"type": "string"},
        "next_step": {"type": "string"},
    },
    "required": ["explanation", "next_step"],
    "additionalProperties": False,
}


def _setting(*names: str, default: str = "") -> str:
    for name in names:
        value = os.getenv(name)
        if value:
            return value.strip()
    return default


def api_config() -> dict:
    return {
        "key": _setting("SUBQ_API_KEY", "AI_KEY"),
        "base_url": _setting("SUBQ_BASE_URL", "AI_API", default="https://api.subq.ai/v1"),
        "model": _setting("SUBQ_MODEL", "MODEL_ID", default="subq-savant-1.4"),
    }


def available() -> bool:
    return bool(api_config()["key"])


def _cache_key(kind: str, payload: dict) -> str:
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False) + PROMPT_VERSION + api_config()["model"]
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _read_cache() -> dict:
    if not CACHE_PATH.exists():
        return {}
    try:
        return json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def _write_cache(key: str, entry: dict) -> None:
    cache = _read_cache()
    cache[key] = entry
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")


def _call(payload_text: str, system: str, schema_name: str, schema: dict) -> dict:
    from openai import OpenAI

    cfg = api_config()
    client = OpenAI(api_key=cfg["key"], base_url=cfg["base_url"], timeout=30.0)
    response = client.chat.completions.create(
        model=cfg["model"],
        reasoning_effort="low",
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": payload_text},
        ],
        response_format={"type": "json_schema", "json_schema": {
            "name": schema_name, "strict": True, "schema": schema,
        }},
    )
    content = response.choices[0].message.content
    return json.loads(content)


def _meta(extra: dict | None = None) -> dict:
    cfg = api_config()
    data = {
        "model": cfg["model"],
        "at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "prompt_version": PROMPT_VERSION,
    }
    if extra:
        data.update(extra)
    return data


def suggest_mapping(headers: list[str], sample_rows: list[dict] | None = None) -> dict:
    """Trả về {'mapping', 'source', 'notes', 'meta'} ; luôn có mapping dự phòng."""
    fallback = synonym_mapping(headers)
    if not available():
        return {"mapping": fallback, "source": "fallback", "notes": "Không có API key.", "meta": _meta()}

    payload = {
        "roles": ROLES,
        "headers": list(headers),
        "sample_rows": (sample_rows or [])[:3],
    }
    key = _cache_key("mapping", payload)
    cache = _read_cache()
    if key in cache:
        entry = dict(cache[key])
        entry["source"] = "cache"
        return entry

    try:
        result = _call(
            json.dumps(payload, ensure_ascii=False),
            SYSTEM_MAPPING, "column_mapping", MAPPING_SCHEMA,
        )
        mapping = {
            role: column for role, column in (result.get("mapping") or {}).items()
            if role in ROLES and column in headers
        }
        entry = {
            "mapping": mapping or fallback,
            "source": "ai" if mapping else "fallback",
            "notes": str(result.get("notes") or ""),
            "meta": _meta({"dropped": len(result.get("mapping") or {}) - len(mapping)}),
        }
    except Exception as exc:  # timeout, 429, JSON hỏng đều dùng dự phòng
        entry = {
            "mapping": fallback,
            "source": "fallback",
            "notes": f"Lỗi AI ({type(exc).__name__}); dùng từ đồng nghĩa.",
            "meta": _meta({"error": type(exc).__name__}),
        }
    _write_cache(key, entry)
    return entry


def _template_explanation(alert: dict) -> str:
    rule = alert.get("rule_id", "?")
    evidence = alert.get("evidence") or {}
    where = []
    if alert.get("iso3"):
        where.append(str(alert["iso3"]))
    if alert.get("year") is not None:
        where.append(str(alert["year"]))
    location = " / ".join(where) or "toàn bộ chỉ tiêu"
    detail = "; ".join(f"{k}={v}" for k, v in sorted(evidence.items()) if k != "message")
    return (
        f"Cảnh báo {rule} tại {location}. "
        f"Bằng chứng ghi nhận: {detail or 'xem chi tiết trong mục bằng chứng'}. "
        "Cần đối chiếu hai hàng gốc trước khi kết luận."
    )


def explain_alert(alert: dict, rule_meta: dict | None = None) -> dict:
    """Giải thích một cảnh báo; không trả về dữ liệu mới hay quyết định duyệt."""
    template = _template_explanation(alert)
    if not available():
        return {"explanation": template, "next_step": "Kiểm tra hai hàng gốc và quyết định duyệt thủ công.",
                "source": "fallback", "meta": _meta()}

    payload = {
        "rule_id": alert.get("rule_id"),
        "severity": alert.get("severity"),
        "iso3": alert.get("iso3"),
        "year": alert.get("year"),
        "evidence": alert.get("evidence") or {},
        "rule_description": (rule_meta or {}).get("description"),
        "thresholds": (rule_meta or {}).get("thresholds") or {},
    }
    key = _cache_key("explain", payload)
    cache = _read_cache()
    if key in cache:
        entry = dict(cache[key])
        entry["source"] = "cache"
        return entry
    try:
        result = _call(
            json.dumps(payload, ensure_ascii=False, default=str),
            SYSTEM_EXPLAIN, "alert_explanation", EXPLAIN_SCHEMA,
        )
        explanation = str(result.get("explanation") or "").strip()
        next_step = str(result.get("next_step") or "").strip()
        if not explanation:
            raise ValueError("empty explanation")
        entry = {
            "explanation": explanation,
            "next_step": next_step or "Kiểm tra hai hàng gốc và quyết định duyệt thủ công.",
            "source": "ai",
            "meta": _meta(),
        }
    except Exception as exc:  # timeout, 429, JSON bị cắt
        entry = {
            "explanation": template,
            "next_step": "Kiểm tra hai hàng gốc và quyết định duyệt thủ công.",
            "source": "fallback",
            "meta": _meta({"error": type(exc).__name__}),
        }
    _write_cache(key, entry)
    return entry


def prompt_meta() -> dict:
    cfg = api_config()
    return {"model": cfg["model"], "prompt_version": PROMPT_VERSION, "base_url": cfg["base_url"]}
