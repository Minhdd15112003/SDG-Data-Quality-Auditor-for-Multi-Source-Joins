"""Mô hình dữ liệu dùng chung (dataclass)."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class DocVersion:
    version_id: str
    label: str
    file_name: str
    sha256: str
    loaded_at: str
    n_pages: int
    reference_date: str | None = None
    indicators_in_scope: list[str] = field(default_factory=list)
    synthetic: bool = False
    redactions: int = 0
    image_pages: list[int] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Chunk:
    chunk_id: str
    version_id: str
    page: int
    indicator: str | None
    target: str | None
    custodian: str | None
    text: str
    section: str  # storyline | table_or_chart | no_storyline | meta | toc

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Claim:
    claim_id: str
    version_id: str
    indicator: str | None
    metric: str | None
    value: float
    unit: str
    year: int | None
    group: str | None
    source_kind: str
    custodian: str | None
    page: int
    snippet: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Finding:
    finding_id: str
    type: str
    severity: str
    indicator: str | None
    message_vi: str
    evidence: list[dict] = field(default_factory=list)
    status: str = "cần người duyệt"

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Answer:
    query: str
    versions_used: list[str]
    summary_vi: str
    points: list[dict] = field(default_factory=list)
    citations: list[dict] = field(default_factory=list)
    conflicts: list[dict] = field(default_factory=list)
    uncertainty_flags: list[str] = field(default_factory=list)
    needs_clarification: bool = False
    clarification_options: list[dict] = field(default_factory=list)
    abstained: bool = False
    mode: str = "mock"
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def citations_verified(self) -> int:
        return sum(1 for c in self.citations if c.get("verified"))

    @property
    def citations_unverified(self) -> int:
        return sum(1 for c in self.citations if not c.get("verified"))


@dataclass
class VersionData:
    """Một phiên bản đã nạp: metadata + chunk + claim + chỉ mục BM25."""

    version: DocVersion
    chunks: list[Chunk]
    claims: list[Claim]
    index: object = None
