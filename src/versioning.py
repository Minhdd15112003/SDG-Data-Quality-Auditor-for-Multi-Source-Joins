"""Tạo phiên bản mô phỏng có kiểm soát và so sánh hai phiên bản."""
from __future__ import annotations

import hashlib
from datetime import datetime

from .claims import claims_from_chunks
from .ingest import with_synthetic_flag
from .models import Chunk, Claim, DocVersion

# (indicator, giá trị cũ, giá trị mới, metric dự kiến, trang)
PLANTED_CHANGES: list[tuple[str, str, str, str, int]] = [
    ("17.2.1", "174.3", "171.2", "oda_total", 3),
    ("17.2.1", "0.26%", "0.28%", "oda_total", 3),
    ("17.2.1", "23.1%", "22.4%", "change:oda_total", 3),
    ("17.3.1", "419.6", "412.3", "tossd_total", 4),
    ("17.3.2", "687", "702", "remittances", 5),
    ("17.8.1", "74%", "76%", "internet_use", 11),
    ("17.9.1", "65.5", "62.1", "odf_technical", 12),
]

ADDED_TEXT = (
    "Synthetic revision note: in 2025, humanitarian assistance from DAC members "
    "amounted to USD 21.4 billion, an increase of 12.0% compared to 2024."
)
REMOVED_MARKER = "1.14 billion"


def make_synthetic_v2(
    version: DocVersion, chunks: list[Chunk]
) -> tuple[DocVersion, list[Chunk], list[Claim], list[dict]]:
    """Sao chép v1, sửa 7 số liệu, thêm 1 đoạn và xóa 1 đoạn.

    Returns:
        (version v2, chunks, claims, ground_truth) — ground_truth để đo recall.
    """
    new_chunks: list[Chunk] = []
    ground_truth: list[dict] = []
    removed_seen = False
    changed_seen: set[tuple[str, str]] = set()
    for chunk in chunks:
        text = chunk.text
        for indicator, old, new, metric, page in PLANTED_CHANGES:
            if chunk.indicator != indicator or old not in text:
                continue
            text = text.replace(old, new, 1)
            if (indicator, old) not in changed_seen:
                changed_seen.add((indicator, old))
                ground_truth.append(
                    {
                        "kind": "changed",
                        "indicator": indicator,
                        "metric": metric,
                        "v1_value": float(old.rstrip("%")),
                        "v2_value": float(new.rstrip("%")),
                        "page": page,
                    }
                )
        if REMOVED_MARKER in text:
            if not removed_seen:
                ground_truth.append(
                    {
                        "kind": "removed",
                        "indicator": chunk.indicator,
                        "metric": "statistics_funding",
                        "v1_value": 1.14,
                        "v2_value": None,
                        "page": chunk.page,
                    }
                )
                removed_seen = True
            continue
        new_chunks.append(
            Chunk(
                chunk_id=chunk.chunk_id.replace("v1-", "v2-"),
                version_id="v2",
                page=chunk.page,
                indicator=chunk.indicator,
                target=chunk.target,
                custodian=chunk.custodian,
                text=text,
                section=chunk.section,
            )
        )

    insert_at = next(
        (i for i, chunk in enumerate(new_chunks) if chunk.indicator == "17.2.1"),
        len(new_chunks),
    )
    new_chunks.insert(
        insert_at + 1,
        Chunk(
            chunk_id="v2-p3-17.2.1-added",
            version_id="v2",
            page=3,
            indicator="17.2.1",
            target=None,
            custodian="OECD",
            text=ADDED_TEXT,
            section="storyline",
        ),
    )
    ground_truth.append(
        {
            "kind": "added",
            "indicator": "17.2.1",
            "metric": "change:humanitarian_assistance",
            "v1_value": None,
            "v2_value": 12.0,
            "page": 3,
        }
    )

    claims = claims_from_chunks(new_chunks)
    suffix = hashlib.sha256(
        "".join(chunk.text for chunk in new_chunks).encode("utf-8")
    ).hexdigest()
    synthetic = DocVersion(
        version_id="v2",
        label="PHIÊN BẢN MÔ PHỎNG",
        file_name="synthetic_v2.txt",
        sha256=suffix,
        loaded_at=datetime.now().isoformat(timespec="seconds"),
        n_pages=version.n_pages,
        reference_date=version.reference_date,
        indicators_in_scope=version.indicators_in_scope,
        synthetic=True,
        image_pages=version.image_pages,
    )
    return with_synthetic_flag(synthetic), new_chunks, claims, ground_truth


def diff_versions(first: list[Claim], second: list[Claim]) -> list[dict]:
    """Bảng so sánh claim giữa hai phiên bản."""
    def bucket(claims: list[Claim]) -> dict[tuple, list[Claim]]:
        mapping: dict[tuple, list[Claim]] = {}
        for claim in claims:
            mapping.setdefault(
                (claim.indicator, claim.metric, claim.year, claim.group, claim.unit), []
            ).append(claim)
        return mapping

    left, right = bucket(first), bucket(second)
    rows: list[dict] = []
    for key in sorted(set(left) | set(right), key=str):
        indicator, metric, year, group, unit = key
        left_claims, right_claims = left.get(key, []), right.get(key, [])
        left_values = sorted({claim.value for claim in left_claims})
        right_values = sorted({claim.value for claim in right_claims})
        if left_claims and right_claims and left_values == right_values:
            continue
        status = "đổi" if left_claims and right_claims else ("mới" if right_claims else "xóa")
        rows.append(
            {
                "chỉ tiêu": indicator,
                "đại lượng": metric,
                "năm": year,
                "phạm vi": group,
                "đơn vị": unit,
                "v1": ", ".join(f"{value:g}" for value in left_values) or "—",
                "v2": ", ".join(f"{value:g}" for value in right_values) or "—",
                "trang v1": left_claims[0].page if left_claims else None,
                "trang v2": right_claims[0].page if right_claims else None,
                "trạng thái": status,
            }
        )
    return rows


def diff_coverage(rows: list[dict], ground_truth: list[dict]) -> float:
    """Recall phát hiện các thay đổi đã cài (dùng cho đánh giá)."""
    if not ground_truth:
        return 0.0
    hits = 0
    for truth in ground_truth:
        for row in rows:
            if row["chỉ tiêu"] != truth["indicator"] or row["đại lượng"] != truth["metric"]:
                continue
            if truth["v2_value"] is None:
                hits += 1
                break
            values = row["v1"] if truth["kind"] == "removed" else row["v2"]
            if not values:
                continue
            matched = False
            for part in str(values).split(","):
                try:
                    if abs(abs(float(part.strip())) - abs(truth["v2_value"])) < 0.05:
                        matched = True
                        break
                except ValueError:
                    continue
            if matched:
                hits += 1
                break
    return hits / len(ground_truth)
