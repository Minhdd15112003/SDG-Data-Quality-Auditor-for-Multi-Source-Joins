"""Test giai đoạn 1: ánh xạ M49 và cấu trúc snapshot."""

import json
from pathlib import Path

from scripts.fetch_data import m49_to_iso3, sha256_file

ROOT = Path(__file__).resolve().parents[1]


def test_m49_pads_leading_zeros():
    assert m49_to_iso3("4") == "AFG"
    assert m49_to_iso3("004") == "AFG"


def test_m49_region_is_not_a_country():
    assert m49_to_iso3("142") is None
    assert m49_to_iso3("1") is None


def test_snapshot_is_self_consistent():
    manifest = json.loads((ROOT / "data/raw/manifest.json").read_text(encoding="utf-8"))
    for info in manifest["sources"].values():
        path = ROOT / info["file"]
        assert path.exists(), info["file"]
        assert sha256_file(path) == info["sha256"], info["file"]
