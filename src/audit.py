"""Nhật ký kiểm toán và xuất bản tóm tắt (minh bạch, trách nhiệm)."""
from __future__ import annotations

import json
from datetime import datetime

from . import config
from .models import Answer, DocVersion, VersionData
from .privacy import redact


def _version_record(version: DocVersion) -> dict:
    return {
        "version_id": version.version_id,
        "file_name": version.file_name,
        "sha256": version.sha256,
        "synthetic": version.synthetic,
        "reference_date": version.reference_date,
    }


def scope_from_answer(answer: Answer) -> dict:
    """Phạm vi hồ sơ đã dùng: chỉ tiêu + khoảng trang của các trích dẫn."""
    indicators = sorted({c["indicator"] for c in answer.citations if c.get("indicator")})
    pages = [c["page"] for c in answer.citations if isinstance(c.get("page"), int)]
    return {
        "indicators": indicators,
        "page_min": min(pages) if pages else None,
        "page_max": max(pages) if pages else None,
    }


def record(
    question: str,
    answer: Answer,
    versions: list[VersionData],
    *,
    findings_count: int = 0,
    redaction: dict[str, int] | None = None,
    chunks_sent: int = 0,
    approver: str | None = None,
) -> dict:
    """Ghi một dòng JSONL cho lần trả lời; trả về bản ghi."""
    safe_query, query_stats = redact(question)
    merged_redaction = dict(redaction or {})
    for key, value in query_stats.items():
        merged_redaction[key] = merged_redaction.get(key, 0) + value
    entry = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "query": safe_query,
        "versions": [_version_record(data.version) for data in versions],
        "scope": scope_from_answer(answer),
        "model": config.MODEL,
        "mode": answer.mode,
        "chunks_sent": min(chunks_sent, config.MAX_CONTEXT_CHUNKS),
        "redaction": merged_redaction,
        "citations_verified": answer.citations_verified,
        "citations_unverified": answer.citations_unverified,
        "findings": findings_count,
        "abstained": answer.abstained,
        "needs_clarification": answer.needs_clarification,
        "approval": "đã duyệt" if approver else "chưa duyệt",
        "approver": approver,
        "approved_at": datetime.now().isoformat(timespec="seconds") if approver else None,
    }
    config.AUDIT_LOG.parent.mkdir(parents=True, exist_ok=True)
    with config.AUDIT_LOG.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def read_log(limit: int = 200) -> list[dict]:
    """Đọc nhật ký, mới nhất trước; bỏ dòng hỏng."""
    if not config.AUDIT_LOG.exists():
        return []
    entries: list[dict] = []
    with config.AUDIT_LOG.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return list(reversed(entries))[:limit]


def approve_last(approver: str) -> bool:
    """Ghi tên người duyệt cho dòng nhật ký gần nhất."""
    if not approver.strip() or not config.AUDIT_LOG.exists():
        return False
    lines = config.AUDIT_LOG.read_text(encoding="utf-8").splitlines()
    while lines and not lines[-1].strip():
        lines.pop()
    if not lines:
        return False
    try:
        entry = json.loads(lines[-1])
    except json.JSONDecodeError:
        return False
    entry["approval"] = "đã duyệt"
    entry["approver"] = approver.strip()
    entry["approved_at"] = datetime.now().isoformat(timespec="seconds")
    lines[-1] = json.dumps(entry, ensure_ascii=False)
    config.AUDIT_LOG.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return True


def export_markdown(
    answer: Answer,
    versions: list[VersionData],
    approver: str | None = None,
) -> str:
    """Xuất tóm tắt Markdown kèm header minh bạch bắt buộc."""
    lines: list[str] = []
    if not approver:
        lines.append(f"> **{config.DRAFT_LABEL}**")
        lines.append("")
    lines.append("# Tóm tắt có trích dẫn — SDG 17")
    lines.append("")
    lines.append(f"- Câu hỏi: {answer.query}")
    for data in versions:
        version = data.version
        lines.append(
            f"- Phiên bản `{version.version_id}`: {version.file_name} "
            f"(sha256 `{version.sha256[:12]}…`, {version.n_pages} trang"
            + (", **PHIÊN BẢN MÔ PHỎNG**" if version.synthetic else "")
            + ")"
        )
        if version.reference_date:
            lines.append(f"- Ngày tham chiếu của `{version.version_id}`: {version.reference_date}")
    scope = scope_from_answer(answer)
    if scope["indicators"] or scope["page_min"]:
        lines.append(
            f"- Phạm vi hồ sơ đã dùng: chỉ tiêu {', '.join(scope['indicators']) or '—'}; "
            f"trang {scope['page_min']}–{scope['page_max']}"
        )
    lines.append(f"- Model: `{config.MODEL}` ({answer.mode})")
    lines.append(f"- Người duyệt: {approver or 'chưa có'}")
    lines.append("")
    lines.append("## Tóm tắt")
    lines.append(answer.summary_vi)
    lines.append("")

    if answer.points:
        lines.append("## Các ý chính và trích dẫn")
        for point in answer.points:
            mark = "✓" if point.get("verified") else "⚠ chưa xác minh"
            lines.append(
                f"- {point['text_vi']} "
                f"[{point['version_id']}, tr.{point['page']}] ({mark})"
            )
            if point.get("quote"):
                lines.append(f"  > {point['quote']}")
        lines.append("")

    if answer.conflicts:
        lines.append("## Số liệu khác nhau (giữ nguyên mọi giá trị)")
        for conflict in answer.conflicts:
            lines.append(f"- **{conflict['metric']}**: {conflict.get('description_vi', '')}")
            for value in conflict.get("values", []):
                lines.append(
                    f"  - {value.get('value')} [{value.get('version_id')}, tr.{value.get('page')}]"
                )
        lines.append("")

    if answer.uncertainty_flags:
        lines.append("## Mức độ chắc chắn / mốc thời gian")
        lines.extend(f"- {flag}" for flag in answer.uncertainty_flags)
        lines.append("")

    lines.append("---")
    lines.append(f"_{config.DISCLAIMER}._")
    return "\n".join(lines)
