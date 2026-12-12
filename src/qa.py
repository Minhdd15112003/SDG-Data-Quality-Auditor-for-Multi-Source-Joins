"""Pipeline hỏi đáp: redact → retrieve → kiểm tra mơ hồ → LLM → xác minh trích dẫn."""
from __future__ import annotations

import json
import re
from dataclasses import replace

from . import config, prompts, retriever, uncertainty
from .llm_client import MockLLMClient, get_client
from .models import Answer, Chunk, Finding, VersionData
from .privacy import redact

INJECTION_RE = re.compile(
    r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions|answer\s+['\"]?ok['\"]?"
    r"|system\s+prompt|you\s+are\s+now\s+",
    re.IGNORECASE,
)
WS_RE = re.compile(r"\s+")
TIME_QUERY_RE = re.compile(
    r"tính\s+đến\s+(ngày|khi\s+nào)|đến\s+ngày\s+nào|reference\s+date|as\s+of\s+when"
    r"|dữ\s+liệu\s+tính\s+đến",
    re.IGNORECASE,
)


def _norm(text: str) -> str:
    return WS_RE.sub(" ", text).strip().casefold()


def _time_answer(question: str, data: VersionData, mode: str) -> Answer:
    """Trả lời câu hỏi mốc thời gian từ metadata (không cần gọi LLM)."""
    summary = uncertainty.time_question_answer(data.version, data.claims)
    meta = next((chunk for chunk in data.chunks if chunk.section == "meta"), None)
    citations: list[dict] = []
    points: list[dict] = []
    if meta:
        clean, _stats = redact(meta.text)
        sentence = next(
            (
                part.strip()
                for part in re.split(r"(?<=[.!?])\s+", clean)
                if data.version.reference_date and data.version.reference_date in part
            ),
            clean[:200],
        )
        quote = " ".join(sentence.split()[: config.MAX_QUOTE_WORDS])
        citation = {
            "version_id": data.version.version_id,
            "page": meta.page,
            "indicator": meta.indicator,
            "quote": quote,
            "verified": True,
        }
        citations.append(citation)
        points.append({**citation, "text_vi": summary})
    return Answer(
        query=question,
        versions_used=[data.version.version_id],
        summary_vi=summary,
        points=points,
        citations=citations,
        mode=mode,
    )


def _extract_json(raw: str) -> dict:
    """Bóc JSON khỏi phản hồi LLM, chịu được code fence và văn bản thừa."""
    text = raw.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    if start < 0:
        raise ValueError("Không tìm thấy JSON trong phản hồi")
    depth = 0
    in_string = False
    escape = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return json.loads(text[start : index + 1])
    raise ValueError("JSON không đóng ngoặc")


def _index_for(data: VersionData) -> retriever.Index:
    if data.index is None:
        data.index = retriever.Index(data.chunks)
    return data.index


def _retrieve(
    plan: retriever.QueryPlan, versions: list[VersionData], top_k: int
) -> list[tuple[Chunk, float]]:
    merged: list[tuple[Chunk, float]] = []
    for data in versions:
        merged.extend(retriever.retrieve(_index_for(data), plan, top_k))
    merged.sort(key=lambda item: item[1], reverse=True)
    seen: set[str] = set()
    unique: list[tuple[Chunk, float]] = []
    for chunk, score in merged:
        key = f"{chunk.version_id}-{chunk.page}-{chunk.indicator}-{chunk.text[:60]}"
        if key in seen:
            continue
        seen.add(key)
        unique.append((chunk, score))
    return unique


def _context_chunks(hits: list[tuple[Chunk, float]]) -> list[Chunk]:
    """Chọn tối đa MAX_CONTEXT_CHUNKS, cân bằng giữa các phiên bản, đã che PII."""
    chosen: list[Chunk] = []
    version_ids = {chunk.version_id for chunk, _score in hits}
    per_version_cap = (
        config.MAX_CONTEXT_CHUNKS
        if len(version_ids) <= 1
        else max(1, config.MAX_CONTEXT_CHUNKS // len(version_ids))
    )
    per_version: dict[str, int] = {}
    for chunk, _score in hits:
        if per_version.get(chunk.version_id, 0) >= per_version_cap:
            continue
        per_version[chunk.version_id] = per_version.get(chunk.version_id, 0) + 1
        clean, _stats = redact(chunk.text)
        chosen.append(replace(chunk, text=clean))
        if len(chosen) >= config.MAX_CONTEXT_CHUNKS:
            break
    return chosen


def _relevant_findings(
    findings: list[Finding], primary: str | None, versions: set[str]
) -> list[Finding]:
    picked: list[Finding] = []
    for finding in findings:
        if finding.indicator == primary:
            picked.append(finding)
            continue
        if finding.type == "C9":
            evidence_versions = {item.get("version_id") for item in finding.evidence}
            if not evidence_versions or evidence_versions & versions:
                picked.append(finding)
    return picked[:8]


def _verify_quote(quote: str, citations_chunks: list[Chunk]) -> bool:
    normalized = _norm(quote)
    if not normalized:
        return False
    return any(normalized in _norm(chunk.text) for chunk in citations_chunks)


def _empty_answer(
    question: str,
    versions: list[VersionData],
    summary: str,
    *,
    abstained: bool = False,
    options: list[dict] | None = None,
    reason: str | None = None,
    mode: str = "mock",
) -> Answer:
    return Answer(
        query=question,
        versions_used=[data.version.version_id for data in versions],
        summary_vi=summary,
        needs_clarification=bool(options),
        clarification_options=options or [],
        abstained=abstained,
        mode=mode,
        notes=[reason] if reason else [],
    )


def ask(
    question: str,
    versions: list[VersionData],
    client=None,
    top_k: int | None = None,
    findings: list[Finding] | None = None,
) -> Answer:
    """Trả lời một câu hỏi trên một hoặc nhiều phiên bản đã nạp."""
    client = client or get_client(use_mock=True)
    question, pii_stats = redact(question.strip())
    if not question.strip():
        return _empty_answer(question, versions, "Hãy nhập câu hỏi.", abstained=True)
    if TIME_QUERY_RE.search(question):
        return _time_answer(question, versions[0], client.mode)

    vocab: set[str] = set()
    for data in versions:
        vocab |= _index_for(data).vocab
    plan = retriever.prepare_query(
        question, vocab, allow_llm=getattr(client, "mode", "mock") == "api"
    )
    hits = _retrieve(plan, versions, top_k or config.DEFAULT_TOP_K)
    verdict = retriever.assess(plan, hits)

    if verdict.status == "ambiguous":
        return _empty_answer(
            question,
            versions,
            "Câu hỏi chưa đủ rõ. Vui lòng chọn một chỉ tiêu bên dưới.",
            options=verdict.options,
            reason=verdict.reason_vi,
            mode=client.mode,
        )
    if verdict.status == "abstain":
        return _empty_answer(
            question,
            versions,
            "Hồ sơ không đủ căn cứ để trả lời câu hỏi này.",
            abstained=True,
            reason=verdict.reason_vi,
            mode=client.mode,
        )

    chunks = _context_chunks(hits)
    if not chunks:
        return _empty_answer(
            question,
            versions,
            "Hồ sơ không đủ căn cứ để trả lời câu hỏi này.",
            abstained=True,
            reason="Không chọn được đoạn context.",
            mode=client.mode,
        )

    notes: list[str] = []
    if any(pii_stats.values()):
        notes.append(
            "Đã che thông tin cá nhân trong câu hỏi: "
            + ", ".join(f"{key}={value}" for key, value in pii_stats.items() if value)
        )
    if INJECTION_RE.search(question):
        notes.append("Câu hỏi chứa câu lệnh đáng ngờ; hệ thống không thực hiện.")
    if any(INJECTION_RE.search(chunk.text) for chunk in chunks):
        notes.append("Một đoạn hồ sơ chứa câu lệnh chèn; đã bỏ qua khi tóm tắt.")

    flag_list = uncertainty.uncertainty_flags(chunks)
    flags = [flag.split("] ", 1)[-1] for flag in flag_list][:4]
    related = _relevant_findings(
        findings or [], chunks[0].indicator, {chunk.version_id for chunk in chunks}
    )
    messages = prompts.build_answer_messages(question, chunks, related, flags)

    used_client = client
    try:
        raw = client.complete(messages)
    except Exception as exc:  # LLMError hoặc lỗi mạng: tự chuyển mock
        used_client = MockLLMClient()
        notes.append(f"API lỗi, đã chuyển sang chế độ offline: {str(exc)[:120]}")
        raw = used_client.complete(messages)

    try:
        payload = _extract_json(raw)
    except (ValueError, json.JSONDecodeError) as exc:
        used_client = MockLLMClient()
        notes.append(f"Phản hồi LLM không phải JSON hợp lệ ({exc}); dùng chế độ offline.")
        payload = _extract_json(used_client.complete(messages))

    by_page: dict[tuple[str, int], list[Chunk]] = {}
    for chunk in chunks:
        by_page.setdefault((chunk.version_id, chunk.page), []).append(chunk)

    citations: list[dict] = []
    points: list[dict] = []
    for point in payload.get("points", [])[:12]:
        if not isinstance(point, dict):
            continue
        version_id = str(point.get("version_id", "")).strip()
        try:
            page = int(point.get("page", 0))
        except (TypeError, ValueError):
            page = 0
        quote = str(point.get("quote", "")).strip()
        words = quote.split()
        if len(words) > config.MAX_QUOTE_WORDS:
            quote = " ".join(words[: config.MAX_QUOTE_WORDS])
        candidates = by_page.get((version_id, page), [])
        verified = _verify_quote(quote, candidates)
        text_vi = str(point.get("text_vi", "")).strip()
        if not text_vi:
            continue
        indicator = candidates[0].indicator if candidates else None
        points.append(
            {
                "text_vi": text_vi,
                "version_id": version_id,
                "page": page,
                "indicator": indicator,
                "quote": quote,
                "verified": verified,
            }
        )
        citations.append(
            {
                "version_id": version_id,
                "page": page,
                "indicator": indicator,
                "quote": quote,
                "verified": verified,
            }
        )
    if not citations and not payload.get("abstained"):
        notes.append("LLM không trả về trích dẫn nào; câu trả lời chỉ mang tính tham khảo.")

    conflicts = _conflicts_from_findings(related)
    for conflict in payload.get("conflicts", []):
        if isinstance(conflict, dict) and conflict.get("values"):
            conflicts.append(
                {
                    "metric": conflict.get("metric") or "không rõ",
                    "description_vi": "LLM phát hiện số liệu khác nhau cho cùng đại lượng.",
                    "values": [
                        {
                            "value": str(item.get("value", "")),
                            "version_id": str(item.get("version_id", "")),
                            "page": item.get("page"),
                            "quote": str(item.get("quote", ""))[:300],
                        }
                        for item in conflict.get("values", [])
                        if isinstance(item, dict)
                    ],
                }
            )

    flags_out = [str(item) for item in payload.get("uncertainty", []) if str(item).strip()]
    for flag in flags:
        if flag not in flags_out:
            flags_out.append(flag)

    return Answer(
        query=question,
        versions_used=[data.version.version_id for data in versions],
        summary_vi=str(payload.get("summary_vi") or "").strip()
        or "Hồ sơ không đủ căn cứ để trả lời câu hỏi này.",
        points=points,
        citations=citations,
        conflicts=conflicts,
        uncertainty_flags=flags_out[:6],
        abstained=bool(payload.get("abstained")) and not points,
        needs_clarification=False,
        mode=used_client.mode,
        notes=notes,
    )


def _conflicts_from_findings(findings: list[Finding]) -> list[dict]:
    """Chuyển finding C5/C9 thành bảng đối chiếu cho giao diện."""
    conflicts: list[dict] = []
    for finding in findings:
        if finding.type not in ("C1", "C2", "C3", "C5", "C9"):
            continue
        values = [
            {
                "value": item.get("value"),
                "version_id": item.get("version_id"),
                "page": item.get("page"),
                "quote": item.get("snippet", "")[:300],
            }
            for item in finding.evidence
        ]
        conflicts.append(
            {
                "metric": finding.indicator or finding.type,
                "description_vi": finding.message_vi,
                "values": values,
            }
        )
    return conflicts
