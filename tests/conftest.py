"""Fixture dùng chung: nạp hồ sơ một lần cho toàn bộ test."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import config  # noqa: E402
from src.claims import claims_from_chunks  # noqa: E402
from src.ingest import load_pdf  # noqa: E402
from src.models import VersionData  # noqa: E402
from src.versioning import make_synthetic_v2  # noqa: E402


@pytest.fixture(scope="session")
def base() -> VersionData:
    path = config.default_pdf()
    if not path.exists():
        pytest.skip("Không có PDF hồ sơ để chạy test tích hợp.")
    version, chunks = load_pdf(path, version_id="v1", label="Bản gốc")
    return VersionData(version, chunks, claims_from_chunks(chunks))


@pytest.fixture(scope="session")
def synthetic(base: VersionData):
    version, chunks, claims, ground_truth = make_synthetic_v2(base.version, base.chunks)
    return VersionData(version, chunks, claims), ground_truth
