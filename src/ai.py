"""Gọi dịch vụ AI: gợi ý ánh xạ cột, phát hiện lỗi từ dữ liệu thô và giải thích cảnh báo.

Bộ phát hiện bằng quy tắc chỉ là phương án dự phòng khi thiếu key hoặc API lỗi.
Mọi kết quả AI đều được kiểm tra lại trước khi dùng; AI không sửa dữ liệu và không duyệt thay người.
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

from src.load import (
    ROLES, _norm_header, suggest_code_scheme,
    suggest_mapping as synonym_mapping,
)

ROOT = Path(__file__).resolve().parents[1]
CACHE_PATH = ROOT / "data" / "ai_cache.json"
PROMPT_VERSION = "2.0"
ALLOWED_SEVERITIES = ("BLOCK", "REVIEW", "INFO")
ALLOWED_CODE_SCHEMES = ("auto", "m49", "iso3", "iso2")
_CACHE_LOCK = threading.RLock()

SYSTEM_MAPPING = (
    "Bạn là trợ lý ánh xạ cột dữ liệu. Chỉ gợi ý cột cho các vai trò được yêu cầu, "
    "chỉ dùng tên cột có trong danh sách, vai trò không xác định được thì trả null. "
    "Không bịa tên cột. Gợi ý code_scheme phù hợp. Trả về JSON đúng schema."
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
        "code_scheme": {"type": "string", "enum": list(ALLOWED_CODE_SCHEMES)},
        "notes": {"type": "string"},
    },
    "required": ["mapping", "code_scheme", "notes"],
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
        "key": _setting("AI_KEY"),
        "base_url": _setting("AI_API"),
        "model": _setting("MODEL_ID"),
    }


def available() -> bool:
    return bool(api_config()["key"])


def _cache_key(kind: str, payload: dict) -> str:
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False) + PROMPT_VERSION + api_config()["model"]
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _atomic_write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _read_cache() -> dict:
    with _CACHE_LOCK:
        if not CACHE_PATH.exists():
            return {}
        try:
            return json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {}


def _update_cache(entries: dict[str, dict]) -> None:
    if not entries:
        return
    with _CACHE_LOCK:
        cache = _read_cache()
        cache.update(entries)
        _atomic_write_json(CACHE_PATH, cache)


def _delete_cache_keys(keys: list[str]) -> None:
    if not keys:
        return
    with _CACHE_LOCK:
        cache = _read_cache()
        changed = False
        for key in keys:
            if cache.pop(key, None) is not None:
                changed = True
        if changed:
            _atomic_write_json(CACHE_PATH, cache)


def _write_cache(key: str, entry: dict) -> None:
    _update_cache({key: entry})


def _cached_ai(key: str) -> dict | None:
    with _CACHE_LOCK:
        cached = _read_cache().get(key)
        if not isinstance(cached, dict):
            return None
        if cached.get("source") == "ai":
            entry = dict(cached)
            entry["source"] = "cache"
            return entry
        _delete_cache_keys([key])
        return None


def _is_transient(exc: BaseException) -> bool:
    from openai import APIConnectionError, APIStatusError

    if isinstance(exc, APIConnectionError) or isinstance(exc, httpx.TransportError):
        return True  # RemoteProtocolError (đứt dòng SSE) được bắn thẳng khi stream đang chạy
    if isinstance(exc, APIStatusError):
        return exc.status_code == 429 or exc.status_code >= 500
    return False


def _call(payload_text: str, system: str, schema_name: str, schema: dict,
          *, timeout: float = 30.0, retries: int = 3) -> dict:
    from openai import OpenAI

    cfg = api_config()
    client = OpenAI(api_key=cfg["key"], base_url=cfg["base_url"], timeout=timeout, max_retries=0)
    last_error: Exception | None = None
    for attempt in range(retries):
        finished = False
        try:
            # Stream để gateway không cắt 504 khi model free suy luận lâu.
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
                stream=True,
            )
            parts: list[str] = []
            for chunk in response:
                if not chunk.choices:
                    continue
                choice = chunk.choices[0]
                if getattr(choice, "finish_reason", None):
                    finished = True
                content = choice.delta.content
                if content:
                    parts.append(content)
            return json.loads("".join(parts))
        except Exception as exc:  # noqa: BLE001 - chỉ thử lại lỗi nhất thời
            last_error = exc
            truncated = isinstance(exc, json.JSONDecodeError) and not finished
            if attempt + 1 >= retries or not (_is_transient(exc) or truncated):
                raise
            delay = min(16.0, 2.0 * (2 ** attempt)) + random.uniform(0, 1)
            time.sleep(delay)
    raise last_error  # không tới đây, giữ cho type checker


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
    fallback_scheme = suggest_code_scheme(headers)
    if not available():
        return {"mapping": fallback, "code_scheme": fallback_scheme, "source": "fallback",
                "notes": "Không có API key.", "meta": _meta()}

    payload = {
        "roles": ROLES,
        "headers": list(headers),
        "sample_rows": (sample_rows or [])[:5],
        "allowed_code_schemes": list(ALLOWED_CODE_SCHEMES),
    }
    key = _cache_key("mapping", payload)
    cached = _cached_ai(key)
    if cached is not None:
        return cached

    try:
        result = _call(
            json.dumps(payload, ensure_ascii=False),
            SYSTEM_MAPPING, "column_mapping", MAPPING_SCHEMA,
        )
        raw_mapping = result.get("mapping") or {}
        mapping = {
            role: column for role, column in raw_mapping.items()
            if role in ROLES and column in headers
        }
        scheme = result.get("code_scheme")
        if scheme not in ALLOWED_CODE_SCHEMES:
            scheme = fallback_scheme
        entry = {
            "mapping": mapping or fallback,
            "code_scheme": scheme,
            "source": "ai" if mapping else "fallback",
            "notes": str(result.get("notes") or ""),
            "meta": _meta({"dropped": len(raw_mapping) - len(mapping)}),
        }
        if mapping:
            _write_cache(key, entry)
    except Exception as exc:  # timeout, 429, JSON hỏng đều dùng dự phòng
        entry = {
            "mapping": fallback,
            "code_scheme": fallback_scheme,
            "source": "fallback",
            "notes": f"Lỗi AI ({type(exc).__name__}); dùng từ đồng nghĩa.",
            "meta": _meta({"error": type(exc).__name__}),
        }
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
    cached = _cached_ai(key)
    if cached is not None:
        return cached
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
        _write_cache(key, entry)
    except Exception as exc:  # timeout, 429, JSON bị cắt
        entry = {
            "explanation": template,
            "next_step": "Kiểm tra hai hàng gốc và quyết định duyệt thủ công.",
            "source": "fallback",
            "meta": _meta({"error": type(exc).__name__}),
        }
    return entry


def prompt_meta() -> dict:
    cfg = api_config()
    return {"model": cfg["model"], "prompt_version": PROMPT_VERSION, "base_url": cfg["base_url"]}
