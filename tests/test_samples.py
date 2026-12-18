"""Dữ liệu mẫu UI được cắt đúng trần, giữ trọn năm và tách khỏi snapshot eval."""

from __future__ import annotations

import json
from pathlib import Path

from src.keys import m49_to_iso3
from src.load import SAMPLES_MANIFEST_PATH, load_sample_pair, sha256_file
from src.normalize import normalize_frame
from src.rules import detect_all, load_rules

ROOT = Path(__file__).resolve().parents[1]
ROW_CAPS = {"pair1": 50, "pair2": 100}
EXPECTED_COUNTRIES = {
    "pair1": {"BLR", "TLS", "SDN", "CUW"},
    "pair2": {"NGA", "ARG", "IND", "UKR", "PLW"},
}


def _iso_set(df, side: str) -> set[str]:
    if side == "a":
        return {iso for code in df["geoAreaCode"] if (iso := m49_to_iso3(code))}
    return {code.strip() for code in df["countryiso3code"] if code.strip()}


def test_sample_files_match_manifest_and_row_caps() -> None:
    manifest = json.loads(SAMPLES_MANIFEST_PATH.read_text(encoding="utf-8"))
    raw_manifest = json.loads((ROOT / "data" / "raw" / "manifest.json").read_text(encoding="utf-8"))
    assert set(manifest["sources"]) == set(raw_manifest["sources"])
    source_fields = {
        "source", "url", "params", "fetched_at", "file", "sha256", "rows", "entities",
        "years", "unit", "pair", "side", "sample_of", "sample_countries",
    }
    for info in manifest["sources"].values():
        assert set(info) == source_fields
    for pair_info in manifest["pairs"].values():
        assert set(pair_info) == {"countries", "max_rows_per_file"}
    for pair_id, cap in ROW_CAPS.items():
        pair = load_sample_pair(pair_id, mapped=False, manifest_path=SAMPLES_MANIFEST_PATH)
        assert len(pair["a"]) <= cap
        assert len(pair["b"]) <= cap
        for side, info in pair["meta"]["sides"].items():
            path = ROOT / info["file"]
            assert path.exists()
            assert sha256_file(path) == info["sha256"]
        assert pair["meta"]["sides"]["a"]["rows"] == len(pair["a"])
        assert pair["meta"]["sides"]["b"]["rows"] == len(pair["b"])


def test_samples_are_diverse_shared_countries_with_all_years() -> None:
    manifest = json.loads(SAMPLES_MANIFEST_PATH.read_text(encoding="utf-8"))
    rules = load_rules()
    for pair_id in ROW_CAPS:
        assert set(manifest["pairs"][pair_id]["countries"]) == EXPECTED_COUNTRIES[pair_id]
        sample = load_sample_pair(pair_id, mapped=False, manifest_path=SAMPLES_MANIFEST_PATH)
        raw = load_sample_pair(pair_id, mapped=False)
        sample_iso = {"a": _iso_set(sample["a"], "a"), "b": _iso_set(sample["b"], "b")}
        assert sample_iso["a"] == sample_iso["b"] == EXPECTED_COUNTRIES[pair_id]
        for side in ("a", "b"):
            selected = sample_iso[side]
            raw_df = raw[side]
            raw_iso = raw_df["geoAreaCode"].map(m49_to_iso3) if side == "a" else raw_df["countryiso3code"].str.strip()
            raw_selected = raw_df[raw_iso.isin(selected)]
            sample_df = sample[side]
            assert len(sample_df) == len(raw_selected)
            if side == "a":
                years = lambda df: df.groupby(df["geoAreaCode"].map(m49_to_iso3))["year"].apply(set).to_dict()
            else:
                years = lambda df: df.groupby(df["countryiso3code"].str.strip())["year"].apply(set).to_dict()
            assert years(sample_df) == years(raw_selected)
        indicator = sample["pair"]["indicator"]
        mapped = load_sample_pair(pair_id, manifest_path=SAMPLES_MANIFEST_PATH)
        a = normalize_frame(mapped["a"], code_scheme="m49", indicator_default=indicator)
        b = normalize_frame(mapped["b"], code_scheme="iso3", indicator_default=indicator)
        result = detect_all(a, b, rules)
        found = {x["rule_id"] for x in result["alerts"]}
        if pair_id == "pair1":
            assert {"PERIOD_GAP_BOTH", "PERIOD_MISSING_ONE", "VALUE_DIFF"} <= found
        else:
            assert "UNIT_DECLARED_MISMATCH" in found and result["stats"]["comparison_blocked"]


def test_ui_samples_do_not_replace_full_raw_data_for_evaluation() -> None:
    full = load_sample_pair("pair1")
    sample = load_sample_pair("pair1", manifest_path=SAMPLES_MANIFEST_PATH)
    assert len(full["a"]) == 5080 and len(full["b"]) == 2387
    assert len(sample["a"]) == 50 and len(sample["b"]) == 44
    pair2 = load_sample_pair("pair2", manifest_path=SAMPLES_MANIFEST_PATH)
    assert len(pair2["a"]) == 100 and len(pair2["b"]) == 55
