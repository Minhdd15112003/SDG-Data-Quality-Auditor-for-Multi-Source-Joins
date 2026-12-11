"""RAG nhẹ: BM25 trên knowledge/*.md, không cần embedding/DB."""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from . import ingest

ROOT = Path(__file__).resolve().parent.parent
KNOWLEDGE = ROOT / "knowledge"


@dataclass(frozen=True)
class Chunk:
    id: str
    title: str
    text: str
    rules: tuple[str, ...]
    source: str
    pages: str


def _parse_front_matter(text: str) -> tuple[dict[str, str], str]:
    if not text.startswith("---"):
        return {}, text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}, text
    meta: dict[str, str] = {}
    for line in parts[1].splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            meta[key.strip()] = value.strip()
    return meta, parts[2].lstrip("\n")


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


@lru_cache(maxsize=1)
def chunks() -> tuple[Chunk, ...]:
    out: list[Chunk] = []
    if not KNOWLEDGE.exists():
        return tuple()
    for path in sorted(KNOWLEDGE.glob("*.md")):
        raw = path.read_text(encoding="utf-8")
        meta, body = _parse_front_matter(raw)
        base_id = meta.get("id", path.stem)
        title = meta.get("title", path.stem)
        rules = tuple(r.strip() for r in meta.get("rules", "").split(",") if r.strip())
        source = meta.get("source", str(path.relative_to(ROOT)))
        pages = meta.get("pages", "")
        sections = re.split(r"(?m)^##\s+", body)
        intro = sections[0].strip()
        if intro:
            out.append(Chunk(f"{base_id}#intro", title, intro, rules, source, pages))
        for section in sections[1:]:
            lines = section.splitlines()
            if not lines:
                continue
            heading = lines[0].strip()
            text = "\n".join(lines[1:]).strip()
            if not text:
                continue
            match = re.match(r"(R\d+)\b", heading)
            section_rules = (match.group(1),) if match else rules
            out.append(Chunk(
                f"{base_id}#{_slug(heading)}", f"{title} — {heading}",
                text, section_rules, source, pages,
            ))
    return tuple(out)


def _tokens(text: str) -> list[str]:
    return [t for t in ingest.norm_name(text).split() if len(t) > 1]


@lru_cache(maxsize=1)
def _index():
    docs = chunks()
    tokenized = [_tokens(chunk.title + " " + chunk.text) for chunk in docs]
    df: dict[str, int] = {}
    for tokens in tokenized:
        for token in set(tokens):
            df[token] = df.get(token, 0) + 1
    n = max(1, len(docs))
    avgdl = sum(len(t) for t in tokenized) / n if tokenized else 1.0
    idf = {token: math.log(1 + (n - freq + 0.5) / (freq + 0.5))
           for token, freq in df.items()}
    return docs, tokenized, idf, avgdl


def retrieve(query: str, k: int = 3, rule: str | None = None) -> list[dict]:
    docs, tokenized, idf, avgdl = _index()
    if not docs:
        return []
    q = _tokens(query)
    if rule:
        q.append(rule.lower())
    k1, b = 1.5, 0.75
    scores = []
    for idx, tokens in enumerate(tokenized):
        length = len(tokens)
        tf: dict[str, int] = {}
        for token in tokens:
            tf[token] = tf.get(token, 0) + 1
        score = 0.0
        for token in q:
            if token not in tf:
                continue
            freq = tf[token]
            score += idf.get(token, 0.0) * (
                freq * (k1 + 1) / (freq + k1 * (1 - b + b * length / avgdl))
            )
        if rule and rule.upper() in docs[idx].rules:
            score += 2.0
        if score > 0:
            scores.append((score, idx))
    scores.sort(reverse=True)
    out = []
    for score, idx in scores[:k]:
        chunk = docs[idx]
        out.append({
            "id": chunk.id, "title": chunk.title, "text": chunk.text,
            "rules": list(chunk.rules), "source": chunk.source,
            "pages": chunk.pages, "score": round(score, 4),
        })
    return out


def retrieve_for_issue(issue, k: int = 2) -> list[dict]:
    query = " ".join(str(x) for x in (
        issue.type, issue.rule, issue.explanation,
        issue.geo_name or "", issue.period or "",
    ))
    return retrieve(query, k=k, rule=issue.rule)


def retrieve_for_issues(issues, k: int = 2) -> dict[str, list[dict]]:
    return {issue.id: retrieve_for_issue(issue, k=k) for issue in issues}


def all_chunks() -> list[dict]:
    return [
        {"id": c.id, "title": c.title, "text": c.text,
         "rules": list(c.rules), "source": c.source, "pages": c.pages}
        for c in chunks()
    ]


@lru_cache(maxsize=1)
def kb_hash() -> str:
    digest = hashlib.sha256()
    for path in sorted(KNOWLEDGE.glob("*.md")):
        digest.update(path.name.encode("utf-8"))
        digest.update(path.read_bytes())
    return digest.hexdigest()
