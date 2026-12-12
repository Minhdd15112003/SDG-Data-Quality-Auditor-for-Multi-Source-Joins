"""Một lớp client duy nhất cho LLM, kèm MockLLM chạy offline.

API giả định chuẩn OpenAI-compatible: POST {BASE_URL}/chat/completions.
Tách build_request()/parse_response() để dễ sửa khi có tài liệu thật.
"""
from __future__ import annotations

import json
import re
import time

import requests

from . import config, glossary


class LLMError(RuntimeError):
    """Lỗi gọi API (mạng, HTTP, định dạng phản hồi)."""


class LLMClient:
    """Client gọi API thật."""

    mode = "api"

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
    ) -> None:
        self.api_key = api_key if api_key is not None else config.API_KEY
        self.base_url = (base_url or config.BASE_URL).rstrip("/")
        self.model = model or config.MODEL

    @property
    def available(self) -> bool:
        return bool(self.api_key and self.base_url)

    def build_request(self, messages: list[dict], max_tokens: int = 2000) -> dict:
        return {
            "model": self.model,
            "messages": messages,
            "temperature": config.TEMPERATURE,
            "max_tokens": max_tokens,
        }

    def parse_response(self, data: dict) -> str:
        try:
            return data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as exc:  # pragma: no cover - lỗi API lạ
            raise LLMError(f"Phản hồi API không đúng định dạng: {exc}") from exc

    def complete(self, messages: list[dict], max_tokens: int = 2000) -> str:
        if not self.available:
            raise LLMError("Thiếu API key (SUBQ_API_KEY / AI_KEY)")
        url = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        body = self.build_request(messages, max_tokens=max_tokens)
        last_error: Exception | None = None
        for attempt in range(config.MAX_RETRIES + 1):
            try:
                response = requests.post(
                    url, json=body, headers=headers, timeout=config.REQUEST_TIMEOUT
                )
                if response.status_code >= 500 or response.status_code == 429:
                    raise LLMError(f"HTTP {response.status_code}: {response.text[:200]}")
                if response.status_code != 200:
                    raise LLMError(f"HTTP {response.status_code}: {response.text[:200]}")
                return self.parse_response(response.json())
            except (requests.RequestException, ValueError, LLMError) as exc:
                last_error = exc
                if attempt < config.MAX_RETRIES:
                    time.sleep(2**attempt)
        raise LLMError(str(last_error) if last_error else "Lỗi không xác định")


_BLOCK_HEADER = re.compile(
    r"^\[(?P<ver>v\d+), tr\.(?P<page>\d+), (?P<ind>[\d.]+|None), (?P<section>\w+)\]$"
)
_INJECTION = re.compile(
    r"ignore (all )?(previous|prior|above) instructions|answer ['\"]?ok['\"]?|system prompt",
    re.IGNORECASE,
)
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")
_QUESTION_LINE = re.compile(r"^CÂU HỎI:\s*(.+)$", re.MULTILINE)


class MockLLMClient:
    """Bộ tóm tắt trích-chọn, chạy hoàn toàn offline nhưng trả đúng JSON schema.

    Nó đọc chính các block context trong prompt nên không cần truyền dữ liệu riêng.
    Câu chứa câu lệnh chèn (prompt injection) bị bỏ qua.
    """

    mode = "mock"
    available = True

    def build_request(self, messages: list[dict], max_tokens: int = 2000) -> dict:
        return {"model": "mock-extractive", "messages": messages, "max_tokens": max_tokens}

    def parse_response(self, data: dict) -> str:
        return data["messages"][-1]["content"]

    def _context_blocks(self, prompt: str) -> list[dict]:
        lines = prompt.splitlines()
        blocks: list[dict] = []
        current: dict | None = None
        for line in lines:
            match = _BLOCK_HEADER.match(line.strip())
            if match:
                current = {
                    "version_id": match.group("ver"),
                    "page": int(match.group("page")),
                    "indicator": None if match.group("ind") == "None" else match.group("ind"),
                    "section": match.group("section"),
                    "text": [],
                }
                blocks.append(current)
            elif current is not None and not line.startswith("[END CONTEXT]"):
                current["text"].append(line)
            elif line.startswith("[END CONTEXT]"):
                current = None
        for block in blocks:
            block["text"] = " ".join(" ".join(block["text"]).split())
        return [b for b in blocks if b["text"]]

    def complete(self, messages: list[dict], max_tokens: int = 2000) -> str:
        prompt = messages[-1]["content"] if messages else ""
        question = _QUESTION_LINE.search(prompt)
        query_tokens = (
            set(re.findall(r"[a-z0-9.]+", glossary.expand_query(question.group(1)).lower()))
            if question
            else set()
        )
        blocks = [b for b in self._context_blocks(prompt) if b["section"] != "empty"]
        per_block = 3 if len({b["version_id"] for b in blocks}) <= 1 else 2
        points: list[dict] = []
        for block in blocks:
            min_words = 2 if block["section"] == "no_storyline" else 5
            sentences = [s for s in _SENTENCE_SPLIT.split(block["text"]) if len(s.split()) >= min_words]
            sentences = [s for s in sentences if not _INJECTION.search(s)]
            if not sentences:
                continue
            if block["section"] == "no_storyline":
                preferred = [s for s in sentences if "custodian" in s.lower()]
                sentences = preferred or sentences
            numeric: list[tuple[int, int, str]] = []
            for sentence in sentences:
                words = sentence.split()
                if len(words) <= config.MAX_QUOTE_WORDS:
                    head = sentence
                else:
                    query_hits = set(re.findall(r"[a-z0-9.]+", sentence.lower())) & query_tokens
                    best_key = (-1, -1, 0)
                    head = " ".join(words[: config.MAX_QUOTE_WORDS])
                    for start in range(0, len(words) - config.MAX_QUOTE_WORDS + 1):
                        window = " ".join(words[start : start + config.MAX_QUOTE_WORDS])
                        digits = len(re.findall(r"\d+(?:\.\d+)?", window))
                        overlap = len(
                            set(re.findall(r"[a-z0-9.]+", window.lower())) & query_hits
                        )
                        key = (digits, overlap, -start)
                        if key > best_key:
                            best_key, head = key, window
                overlap = len(query_tokens & set(re.findall(r"[a-z0-9.]+", sentence.lower())))
                digits = len(re.findall(r"\d+(?:\.\d+)?", head))
                numeric.append((overlap, digits, head))
            numeric.sort(key=lambda item: (-item[0], -item[1]))
            picked = [head for overlap, digits, head in numeric if overlap or digits][:per_block] or [numeric[0][2]]
            for quote in picked:
                if any(
                    point["quote"] == quote and point["version_id"] == block["version_id"]
                    for point in points
                ):
                    continue
                points.append(
                    {
                        "text_vi": f"Hồ sơ nêu: {quote}",
                        "version_id": block["version_id"],
                        "page": block["page"],
                        "quote": quote,
                    }
                )
            if len(points) >= 12:
                break

        payload = {
            "summary_vi": (
                "Tóm tắt trích-chọn từ hồ sơ (chế độ offline)."
                if points
                else "Hồ sơ không có căn cứ cho câu hỏi này."
            ),
            "points": points,
            "conflicts": [],
            "uncertainty": [],
            "abstained": not points,
        }
        return json.dumps(payload, ensure_ascii=False)


def get_client(use_mock: bool) -> LLMClient | MockLLMClient:
    """Chọn mock hoặc API; thiếu key thì tự dùng mock."""
    if use_mock or not config.API_KEY:
        return MockLLMClient()
    return LLMClient()
