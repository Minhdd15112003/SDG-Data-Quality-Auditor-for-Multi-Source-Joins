"""Client AI (OpenAI-compatible) + validate output + fallback offline.

AI chỉ trả nhận định/proposal; không bao giờ trả message hiển thị.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import catalog, prompts

ROOT = Path(__file__).resolve().parent.parent


def _load_env() -> dict[str, str]:
    values: dict[str, str] = {}
    path = ROOT / ".env"
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def _secrets() -> dict[str, str]:
    """Streamlit Cloud đặt key ở app Secrets, không có file .env."""
    try:
        import streamlit as st

        return {str(k): str(v) for k, v in st.secrets.items()}
    except Exception:
        return {}


@dataclass
class AIConfig:
    api_key: str = ""
    base_url: str = ""
    model: str = ""
    timeout: float = 120.0

    @classmethod
    def from_env(cls) -> "AIConfig":
        raw = _load_env()
        secrets = _secrets()

        def pick(name: str, default: str = "") -> str:
            return os.environ.get(name) or secrets.get(name) or raw.get(name, default)

        return cls(
            api_key=pick("AI_KEY"),
            base_url=pick("AI_API", "https://kiraai.vn/api/v1"),
            model=pick("MODEL_ID", "subq-savant-1.4"),
            timeout=float(pick("AI_TIMEOUT", "120") or 120),
        )


@dataclass
class AIResult:
    status: str  # ok | offline | invalid
    model: str = ""
    prompt_version: str = prompts.PROMPT_VERSION
    kb_hash: str = ""
    reviews: dict[str, dict] = field(default_factory=dict)
    proposals: list[dict] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    latency: float = 0.0
    usage: dict = field(default_factory=dict)
    raw: str = ""

    @property
    def confirmed(self) -> int:
        return sum(1 for r in self.reviews.values() if r.get("verdict") == "confirm")

    @property
    def rejected(self) -> int:
        return sum(1 for r in self.reviews.values() if r.get("verdict") == "reject")

    @property
    def reclassified(self) -> int:
        return sum(1 for r in self.reviews.values() if r.get("verdict") == "reclassify")


def _issue_payload(issue) -> dict:
    return {
        "issue_id": issue.id,
        "type": issue.type,
        "severity": issue.severity,
        "source": issue.source,
        "geo_code": issue.geo_code,
        "geo_name": issue.geo_name,
        "period": issue.period,
        "rule": issue.rule,
        "explanation": issue.explanation,
        "detail": issue.detail,
        "evidence_rows": issue.rows[:10],
    }


def build_payload(issues, uncertain, kb_by_issue=None) -> dict:
    kb_by_issue = kb_by_issue or {}
    return {
        "indicator": "SDG 17.8.1 — tỷ lệ người dùng Internet",
        "issues": [_issue_payload(issue) for issue in issues],
        "uncertain_rows": uncertain[:100],
        "knowledge": {
            issue_id: chunks for issue_id, chunks in kb_by_issue.items()
        },
    }


def prompt_hash(issues, uncertain, kb_by_issue=None, model: str = "") -> str:
    payload = build_payload(issues, uncertain, kb_by_issue)
    text = prompts.SYSTEM_PROMPT + json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha1(f"{prompts.PROMPT_VERSION}|{model}|{text}".encode("utf-8")).hexdigest()


def _extract_json(text: str):
    text = (text or "").strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("Không tìm thấy JSON trong output")
    return json.loads(text[start:end + 1])


def _evidence_allowed(issue) -> set[tuple[str, int]]:
    allowed = set()
    for row in issue.rows:
        try:
            allowed.add((str(row.get("Nguồn", "")), int(row.get("Dòng", 0))))
        except (TypeError, ValueError):
            continue
    return allowed


def _valid_evidence(items, allowed: set[tuple[str, int]]) -> bool:
    if not items:
        return False
    for item in items:
        try:
            key = (str(item.get("source", "")), int(item.get("row", 0)))
        except (TypeError, ValueError):
            return False
        if key not in allowed:
            return False
    return True


def _validate(data: dict, issues, uncertain, kb_by_issue, config) -> AIResult:
    result = AIResult(status="ok", model=config.model)
    issue_by_id = {issue.id: issue for issue in issues}
    kb_ids = {
        issue_id: {chunk.get("id") for chunk in chunks}
        for issue_id, chunks in (kb_by_issue or {}).items()
    }
    uncertain_allowed = {
        (str(item.get("source", "")), int(item.get("row_no", 0)))
        for item in uncertain or []
        if item.get("row_no") is not None
    }
    issue_allowed = set()
    for issue in issues:
        issue_allowed |= _evidence_allowed(issue)
    allowed_evidence = uncertain_allowed | issue_allowed

    for item in data.get("reviews", []) or []:
        issue_id = str(item.get("issue_id", ""))
        issue = issue_by_id.get(issue_id)
        if issue is None:
            result.errors.append(f"review lạ issue_id={issue_id}")
            continue
        verdict = str(item.get("verdict", ""))
        if verdict not in {"confirm", "reject", "reclassify", "uncertain"}:
            result.errors.append(f"verdict lạ cho {issue_id}")
            continue

        citations = [str(c) for c in (item.get("citation_ids") or [])]
        allowed_citations = kb_ids.get(issue_id, set())
        invalid = [c for c in citations if c not in allowed_citations]
        if invalid:
            result.errors.append(f"citation lạ cho {issue_id}: {invalid}")
        citations = [c for c in citations if c in allowed_citations]

        evidence = item.get("evidence_rows") or []
        evidence_ok = _valid_evidence(evidence, _evidence_allowed(issue))
        if not evidence_ok:
            result.errors.append(f"evidence không khớp issue {issue_id}")

        proposed_type = item.get("proposed_type")
        if proposed_type is not None and proposed_type not in catalog.TYPES:
            result.errors.append(f"proposed_type lạ cho {issue_id}")
            proposed_type = None
        if verdict == "reclassify" and proposed_type is None:
            result.errors.append(f"reclassify thiếu proposed_type cho {issue_id}")
            continue

        try:
            confidence = float(item.get("confidence", 0.0))
        except (TypeError, ValueError):
            confidence = 0.0
        confidence = max(0.0, min(1.0, confidence))
        result.reviews[issue_id] = {
            "verdict": verdict,
            "proposed_type": proposed_type,
            "confidence": confidence,
            "citation_ids": citations,
            "citations_valid": not invalid,
            "evidence_rows": evidence,
            "evidence_valid": evidence_ok,
            "rationale": str(item.get("rationale", "")),
        }

    seen = set()
    for item in data.get("proposals", []) or []:
        type_ = str(item.get("type", ""))
        if type_ not in {"key_mismatch", "unit_mismatch"}:
            result.errors.append(f"proposal type không được phép: {type_}")
            continue
        source = str(item.get("source", ""))
        if source not in {"A", "B", "AB"}:
            result.errors.append(f"proposal source lạ: {source}")
            continue
        evidence = item.get("evidence_rows") or []
        if not _valid_evidence(evidence, allowed_evidence):
            result.errors.append("proposal evidence không khớp dữ liệu")
            continue
        citations = [str(c) for c in (item.get("citation_ids") or [])]
        all_kb = set().union(*kb_ids.values()) if kb_ids else set()
        invalid = [c for c in citations if c not in all_kb]
        if invalid:
            result.errors.append(f"proposal citation lạ: {invalid}")
        citations = [c for c in citations if c in all_kb]
        try:
            confidence = float(item.get("confidence", 0.0))
        except (TypeError, ValueError):
            confidence = 0.0
        confidence = max(0.0, min(1.0, confidence))
        proposal = {
            "case_id": item.get("case_id"),
            "type": type_,
            "source": source,
            "geo_code": item.get("geo_code"),
            "period": item.get("period"),
            "severity": str(item.get("severity", "medium")),
            "confidence": confidence,
            "citation_ids": citations,
            "citations_valid": not invalid,
            "evidence_rows": evidence,
            "slots": item.get("slots") or {},
            "rationale": str(item.get("rationale", "")),
        }
        key = (proposal["type"], proposal["source"],
               proposal["geo_code"], proposal["period"])
        if key in seen:
            continue
        seen.add(key)
        result.proposals.append(proposal)

    if not result.reviews and not result.proposals and result.errors:
        result.status = "invalid"
    return result


def review(issues, uncertain=None, kb_by_issue=None, config: AIConfig | None = None,
           client=None, kb_hash: str = "") -> AIResult:
    """Gọi AI một lần cho toàn bộ ứng viên; lỗi mạng -> fallback offline."""
    cfg = config or AIConfig.from_env()
    if client is None and not cfg.api_key:
        return AIResult(status="offline", model=cfg.model, kb_hash=kb_hash,
                        errors=["Thiếu AI_KEY trong .env hoặc Secrets"])
    payload = build_payload(issues, uncertain or [], kb_by_issue or {})
    started = time.time()
    try:
        if client is None:
            from openai import OpenAI

            client = OpenAI(api_key=cfg.api_key, base_url=cfg.base_url,
                            timeout=cfg.timeout)
        response = client.chat.completions.create(
            model=cfg.model,
            messages=[
                {"role": "system", "content": prompts.SYSTEM_PROMPT},
                {"role": "user", "content": prompts.user_prompt(payload)},
            ],
            temperature=0,
            max_tokens=6000,
            response_format={"type": "json_object"},
        )
        content = response.choices[0].message.content or ""
        data = _extract_json(content)
        result = _validate(data, issues, uncertain or [], kb_by_issue or {}, cfg)
        result.latency = round(time.time() - started, 2)
        result.kb_hash = kb_hash
        usage = getattr(response, "usage", None)
        if usage is not None:
            result.usage = usage.model_dump() if hasattr(usage, "model_dump") else dict(usage)
        result.raw = content[:4000]
        return result
    except Exception as exc:  # noqa: BLE001 - fallback cho demo
        return AIResult(
            status="offline", model=cfg.model, kb_hash=kb_hash,
            errors=[f"{type(exc).__name__}: {exc}"],
            latency=round(time.time() - started, 2),
        )


def proposal_to_issue(proposal: dict, geo_names: dict[str, str]):
    """Chuyển proposal thành Issue để hiển thị message chuẩn (không phải message AI)."""
    from . import rules

    type_ = proposal["type"]
    geo = proposal.get("geo_code")
    period = proposal.get("period")
    name = geo_names.get(geo, geo or "?")
    slots = proposal.get("slots") or {}
    rows = []
    for item in proposal.get("evidence_rows", [])[:5]:
        rows.append({
            "Nguồn": item.get("source", "?"), "Dòng": item.get("row", "?"),
            "Địa phương (gốc)": slots.get("geo_raw", name),
            "Kỳ": period if period is not None else "",
            "Giá trị (gốc)": "", "Đơn vị (gốc)": "",
        })
    if type_ == "key_mismatch":
        if geo and geo in geo_names:
            rendered = catalog.render(
                "key_mismatch_fuzzy",
                geo_raw=slots.get("geo_raw", name),
                geo_name=name,
                score_pct=slots.get("score_pct", "?"),
            )
        else:
            rendered = catalog.render(
                "key_mismatch_unmapped",
                name=slots.get("geo_raw", name),
                count=slots.get("count", 1),
            )
    else:
        rendered = catalog.render(
            "unit_mismatch_unknown",
            unit_a=slots.get("unit_a", "?"),
            unit_b=slots.get("unit_b", "?"),
        )
    iid = f"{type_}|{proposal.get('source', 'AB')}|{geo or '-'}|{period if period is not None else '-'}|ai"
    return rules.Issue(
        id=iid, type=type_, severity=proposal.get("severity", "medium"),
        source=proposal.get("source", "AB"), geo_code=geo, geo_name=name,
        period=period, rule=catalog.rule_for(type_),
        explanation=rendered.explanation, suggestion=rendered.suggestion,
        rows=rows, detail={"proposal": proposal},
        template_id=rendered.template_id, message_key=rendered.message_key,
        origin="ai", ai=proposal,
    )
