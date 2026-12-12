"""Kiểm thử nạp PDF, chia đoạn và trích xuất claim."""
from __future__ import annotations

from src.models import VersionData


def test_ingest_metadata_and_coverage(base: VersionData):
    version, chunks, claims = base.version, base.chunks, base.claims
    assert version.n_pages == 18
    assert version.reference_date == "30 April 2026"
    assert len(chunks) >= 60
    assert "17.2.1" in {chunk.indicator for chunk in chunks}
    assert any(chunk.section == "no_storyline" for chunk in chunks)
    assert any(chunk.section == "table_or_chart" for chunk in chunks)
    assert len(version.image_pages) >= 5
    assert version.redactions == 0  # PII chỉ bị che khi hiển thị, không đếm vào metadata


def test_chunks_have_required_fields(base: VersionData):
    for chunk in base.chunks:
        assert chunk.chunk_id
        assert chunk.version_id == "v1"
        assert chunk.page >= 1
        assert chunk.section in {"storyline", "table_or_chart", "no_storyline", "meta", "toc"}
        assert chunk.text.strip()


def test_claims_are_positive_and_located(base: VersionData):
    assert len(base.claims) >= 200
    for claim in base.claims[:80]:
        assert claim.page >= 1
        assert claim.snippet
        assert claim.value == claim.value  # không NaN


def test_known_values_extracted(base: VersionData):
    oda = [claim for claim in base.claims if claim.indicator == "17.2.1"]
    assert any(abs(claim.value - 174.3) < 0.05 for claim in oda)
    remittance = [claim for claim in base.claims if claim.indicator == "17.3.2"]
    assert any(abs(claim.value - 687) < 0.05 for claim in remittance)
    internet = [claim for claim in base.claims if claim.indicator == "17.8.1"]
    assert any(abs(claim.value - 74) < 0.05 for claim in internet)
