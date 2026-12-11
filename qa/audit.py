"""Manifest phiên bản nguồn, quy tắc ghép và nhật ký người duyệt."""

from __future__ import annotations

from datetime import datetime

from . import RULES_VERSION, __version__, catalog
from .rules import Issue


def build_manifest(files: list[dict], mapping_a: dict, mapping_b: dict,
                   units: dict, config: dict) -> dict:
    return {
        "app_version": __version__,
        "rules_version": RULES_VERSION,
        "catalog_version": catalog.TEMPLATE_VERSION,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "files": files,
        "mapping": {"A": mapping_a, "B": mapping_b},
        "units": units,
        "config": config,
    }


def build_export(manifest: dict, issues: list[Issue], reviews: list[dict],
                 ai: dict | None = None) -> dict:
    """Chỉ xuất trường tổng hợp + hàng gốc đã lọc, không xuất cột cá nhân."""
    export = {
        "manifest": manifest,
        "issues": [
            {
                "id": issue.id,
                "type": issue.type,
                "severity": issue.severity,
                "source": issue.source,
                "geo_code": issue.geo_code,
                "geo_name": issue.geo_name,
                "period": issue.period,
                "rule": issue.rule,
                "template_id": issue.template_id,
                "message_key": issue.message_key,
                "explanation": issue.explanation,
                "suggestion": issue.suggestion,
                "origin": issue.origin,
                "evidence": issue.rows,
            }
            for issue in issues
        ],
        "reviews": reviews,
    }
    if ai:
        export["ai"] = {
            "status": ai.get("status"),
            "model": ai.get("model"),
            "prompt_version": ai.get("prompt_version"),
            "kb_hash": ai.get("kb_hash"),
            "reviews": ai.get("reviews", {}),
            "proposals": ai.get("proposals", []),
            "errors": ai.get("errors", []),
            "usage": ai.get("usage", {}),
            "policy": "advisory: người duyệt quyết định, AI không sửa kết quả rules",
        }
    return export
