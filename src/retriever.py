"""Truy xuất BM25 chạy local, mở rộng truy vấn và phát hiện câu hỏi mơ hồ."""
from __future__ import annotations

import difflib
import json
import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache

from rank_bm25 import BM25Okapi

from . import config, glossary
from .models import Chunk, Claim

STOPWORDS = {
    "the", "a", "an", "of", "in", "on", "to", "for", "and", "or", "is", "are", "was",
    "were", "be", "been", "by", "with", "from", "at", "as", "that", "this", "these",
    "those", "it", "its", "their", "they", "we", "you", "what", "which", "how", "much",
    "many", "year", "years", "number", "data", "statistics", "please", "tell", "me",
    "about", "la", "là", "cua", "của", "va", "và", "nam", "năm", "bao", "nhieu", "nhiêu",
    "số", "liệu", "nào", "gì", "có", "không", "được", "trong", "tại", "đến", "tính",
    "mới", "nhất", "gần", "đây", "so", "sánh", "thế", "như", "ra", "sao", "cho",
    "biết", "hỏi", "về", "các", "những", "một", "hai", "ba", "hiện", "nay", "đang",
    "đã", "sẽ", "bị", "do", "vì", "nếu", "khi", "thì", "mà", "cũng", "rất", "hơn",
    "kém", "cao", "thấp", "lớn", "nhóm", "cấp", "vực", "nước", "quốc", "gia", "toàn",
    "cầu", "thế", "giới", "dùng", "sử", "dụng", "tỷ", "triệu", "nghìn", "đô", "la",
}
TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9.%']*")
PROPER_RE = re.compile(r"[^\W\d_][\w]*", re.UNICODE)


def _fold(text: str) -> str:
    """Bỏ dấu tiếng Việt để so khớp (đ → d)."""
    text = text.replace("đ", "d").replace("Đ", "D")
    return "".join(
        char for char in unicodedata.normalize("NFD", text) if not unicodedata.combining(char)
    )


GLOSSARY_WORDS = {
    word.lower()
    for key in glossary.VI_EN
    for word in _fold(key).split()
}


def _proper_unknowns(query: str, vocab: set[str]) -> list[str]:
    """Tên riêng không có trong hồ sơ (bỏ từ đầu câu vì viết hoa không đáng tin)."""
    unknown: list[str] = []
    for match in PROPER_RE.finditer(query):
        if match.start() == 0:
            continue
        word = match.group(0)
        if not word[0].isupper():
            continue
        folded = _fold(word).lower()
        if (
            len(folded) < 2
            or folded in STOPWORDS
            or folded in vocab
            or folded in glossary.DOMAIN_WORDS
            or folded in GLOSSARY_WORDS
        ):
            continue
        unknown.append(word)
    return unknown


def tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    for raw in TOKEN_RE.findall(text.lower()):
        token = raw.strip(".'")
        if not token or token in STOPWORDS or len(token) == 1:
            continue
        if len(token) > 4 and token.endswith("s") and not token.endswith("ss"):
            token = token[:-1]
        tokens.append(token)
    return tokens


@dataclass
class QueryPlan:
    original: str
    expanded: str
    tokens: list[str]
    indicator_hint: str | None = None
    known_terms: list[str] = field(default_factory=list)
    unknown_entities: list[str] = field(default_factory=list)
    used_llm_rewrite: bool = False


@dataclass
class Assessed:
    status: str  # ok | ambiguous | abstain
    options: list[dict] = field(default_factory=list)
    reason_vi: str = ""


class Index:
    """Chỉ mục BM25 riêng cho một phiên bản."""

    def __init__(self, chunks: list[Chunk]) -> None:
        self.chunks = [c for c in chunks if c.section not in ("meta", "toc")]
        self.corpus = [
            tokenize(f"{c.text} {c.indicator or ''} {c.custodian or ''}") for c in self.chunks
        ]
        self.bm25 = BM25Okapi(self.corpus) if self.corpus else None
        self.vocab = {token for doc in self.corpus for token in doc}

    def search(
        self, tokens: list[str], top_k: int, only_indicator: str | None = None
    ) -> list[tuple[Chunk, float]]:
        if not self.bm25 or not tokens:
            return []
        raw = self.bm25.get_scores(tokens)
        ranked = sorted(
            ((self.chunks[i], float(raw[i])) for i in range(len(self.chunks))),
            key=lambda item: item[1],
            reverse=True,
        )
        if only_indicator:
            filtered = [item for item in ranked if item[0].indicator == only_indicator]
            if filtered:
                return filtered[:top_k]
        return [item for item in ranked if item[1] > 0][:top_k]


def _fix_unknown(tokens: list[str], vocab: set[str]) -> tuple[list[str], list[str]]:
    """Sửa lỗi chính tả tiếng Anh; trả về (tokens, token không nhận diện được)."""
    fixed: list[str] = []
    unknown: list[str] = []
    for token in tokens:
        if token in vocab or token in glossary.DOMAIN_WORDS or any(ch.isdigit() for ch in token):
            fixed.append(token)
            continue
        if token.isascii():
            match = difflib.get_close_matches(token, list(vocab), n=1, cutoff=config.FUZZY_CUTOFF)
            if match:
                fixed.append(match[0])
                continue
        fixed.append(token)
        unknown.append(token)
    return fixed, unknown


@lru_cache(maxsize=64)
def _rewrite_cached(query: str) -> str:
    """Viết lại câu hỏi tiếng Việt thành từ khóa tiếng Anh (một lần gọi API)."""
    from . import prompts
    from .llm_client import LLMClient, LLMError

    client = LLMClient()
    if not client.available:
        return ""
    try:
        raw = client.complete(
            [
                {"role": "system", "content": prompts.REWRITE_SYSTEM_PROMPT},
                {"role": "user", "content": query},
            ],
            max_tokens=120,
        )
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        if not match:
            return ""
        keywords = json.loads(match.group(0)).get("keywords", [])
        return " ".join(str(k) for k in keywords if k)
    except (LLMError, ValueError, KeyError):
        return ""


def prepare_query(query: str, vocab: set[str], allow_llm: bool = True) -> QueryPlan:
    """Mở rộng truy vấn bằng glossary (và LLM nếu bật), sửa lỗi chính tả."""
    code = glossary.indicator_hint(query)
    expanded = glossary.expand_query(query)
    used_llm = False
    has_vietnamese = any(not ch.isascii() for ch in query)
    if allow_llm and has_vietnamese and not code:
        rewritten = _rewrite_cached(query)
        if rewritten:
            expanded = f"{expanded} {rewritten}"
            used_llm = True
    # Bỏ các từ tiếng Việt chưa dịch được (tránh mảnh từ vụn vào BM25).
    ascii_only = re.sub(r"\S*[^\x00-\x7F]\S*", " ", expanded)
    tokens = tokenize(ascii_only)
    tokens, unknown = _fix_unknown(tokens, vocab)
    known = [
        token
        for token in tokens
        if not token.isdigit() and (token in vocab or token in glossary.DOMAIN_WORDS)
    ]
    proper = _proper_unknowns(query, vocab)
    unknown_entities = proper + (unknown if not known else [])
    return QueryPlan(
        original=query,
        expanded=expanded,
        tokens=tokens,
        indicator_hint=code or glossary.keyword_hint(ascii_only),
        known_terms=known,
        unknown_entities=unknown_entities,
        used_llm_rewrite=used_llm,
    )


def assess(plan: QueryPlan, hits: list[tuple[Chunk, float]]) -> Assessed:
    """Quyết định trả lời / hỏi lại / không đủ căn cứ."""
    if plan.unknown_entities:
        return Assessed(
            "abstain",
            reason_vi=(
                "Câu hỏi nhắc tới đối tượng không có trong hồ sơ: "
                + ", ".join(sorted(set(plan.unknown_entities)))
            ),
        )
    if not hits or hits[0][1] < config.MIN_TOP_SCORE:
        return Assessed("abstain", reason_vi="Không có đoạn nào vượt ngưỡng liên quan.")
    if (
        len(plan.tokens) < config.MIN_QUERY_TERMS
        and not glossary.indicator_hint(plan.original)
        and not any(re.search(r"\d", token) for token in plan.tokens)
    ):
        return Assessed(
            "ambiguous",
            options=_options(hits, plan),
            reason_vi="Câu hỏi quá ngắn, chưa rõ chỉ tiêu hoặc đại lượng cần tra.",
        )
    top_score = hits[0][1]
    near = [item for item in hits if item[1] >= top_score * config.AMBIG_RATIO]
    indicators = {item[0].indicator for item in near if item[0].indicator}
    if len(indicators) >= config.AMBIG_INDICATORS and not plan.indicator_hint:
        return Assessed(
            "ambiguous",
            options=_options(near, plan),
            reason_vi="Nhiều chỉ tiêu có mức liên quan gần như nhau.",
        )
    return Assessed("ok")


def _options(hits: list[tuple[Chunk, float]], plan: QueryPlan) -> list[dict]:
    labels = glossary.indicator_options()
    seen: list[str] = []
    for chunk, _score in hits:
        if chunk.indicator and chunk.indicator not in seen:
            seen.append(chunk.indicator)
        if len(seen) >= 4:
            break
    return [
        {"indicator": code, "label": f"{code} — {labels.get(code, '')}".strip()}
        for code in seen
    ]


def retrieve(
    index: Index, plan: QueryPlan, top_k: int | None = None
) -> list[tuple[Chunk, float]]:
    return index.search(plan.tokens, top_k or config.DEFAULT_TOP_K, plan.indicator_hint)


def claims_for_indicator(claims: list[Claim], indicator: str | None) -> list[Claim]:
    if not indicator:
        return []
    return [claim for claim in claims if claim.indicator == indicator]
