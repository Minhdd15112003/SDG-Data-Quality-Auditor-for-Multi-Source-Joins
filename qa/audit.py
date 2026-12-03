"""Manifest phiên bản nguồn, quy tắc ghép và nhật ký người duyệt."""

from __future__ import annotations

from datetime import datetime

from . import RULES_VERSION, __version__
from .rules import Issue


def build_manifest(files: list[dict], mapping_a: dict, mapping_b: dict,
                   units: dict, config: dict) -> dict:
    return {
        "app_version": __version__,
        "rules_version": RULES_VERSION,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "files": files,
        "mapping": {"A": mapping_a, "B": mapping_b},
        "units": units,
        "config": config,
    }


def build_export(manifest: dict, issues: list[Issue], reviews: list[dict]) -> dict:
    """Chỉ xuất trường tổng hợp + hàng gốc đã lọc, không xuất cột cá nhân."""
    return {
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
                "explanation": issue.explanation,
                "suggestion": issue.suggestion,
                "evidence": issue.rows,
            }
            for issue in issues
        ],
        "reviews": reviews,
    }
