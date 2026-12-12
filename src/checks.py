"""Kiểm tra chất lượng dữ liệu khi ghép nhiều nguồn (C1-C9).

Mỗi check là hàm thuần, chỉ cảnh báo kèm bằng chứng, không tự sửa số liệu.
"""
from __future__ import annotations

import re
from collections import defaultdict

from . import config
from .claims import SCALE, claims_by_agency
from .models import Chunk, Claim, Finding, VersionData

CURRENCY_PAIR_RE = re.compile(
    r"from\s+(?:USD\s*|US\$|\$)\s*(\d{1,3}(?:,\d{3})*(?:\.\d+)?|\d+(?:\.\d+)?)\s*"
    r"(million|billion|trillion)?\s*(?:to|and)\s+(?:USD\s*|US\$|\$)\s*"
    r"(\d{1,3}(?:,\d{3})*(?:\.\d+)?|\d+(?:\.\d+)?)\s*(million|billion|trillion)?",
    re.IGNORECASE,
)
PCT_NEAR_RE = re.compile(r"(?<![\w.])([+\-\u2212]?\d+(?:\.\d+)?)\s*(?:%|per\s*cent\b)", re.I)
SHARE_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(?:%|per\s*cent\b)[^.]{0,40}\bof\s+(?:the\s+)?total", re.IGNORECASE
)
AMOUNT_IN_TEXT_RE = re.compile(
    r"(?:USD\s*|US\$|\$)\s*(\d{1,3}(?:,\d{3})*(?:\.\d+)?|\d+(?:\.\d+)?)\s*"
    r"(million|billion|trillion)\b",
    re.IGNORECASE,
)
COMPONENT_RE = re.compile(r"(\d{1,3})\s+(?:were\s+)?in\s+[A-Z]")
TOTAL_COUNT_RE = re.compile(r"(\d{1,3})\s+(?:countries|economies|members)\b", re.IGNORECASE)
SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")


def _evidence(version_id: str, page: int, snippet: str, value: float | None = None) -> dict:
    return {
        "version_id": version_id,
        "page": page,
        "snippet": snippet[:300],
        "value": value,
    }


def _finding(type_: str, severity: str, indicator: str | None, message: str, evidence: list[dict], suffix: str = "") -> Finding:
    return Finding(
        finding_id=f"{type_}-{suffix or indicator or 'x'}",
        type=type_,
        severity=severity,
        indicator=indicator,
        message_vi=message,
        evidence=evidence,
    )


def check_c1_growth(version_id: str, chunks: list[Chunk]) -> tuple[list[Finding], int]:
    """C1: tính lại % tăng/giảm khi văn bản nêu hai giá trị."""
    findings: list[Finding] = []
    checked = 0
    for chunk in chunks:
        if chunk.section != "storyline":
            continue
        for sentence in SENTENCE_SPLIT.split(chunk.text):
            for match in CURRENCY_PAIR_RE.finditer(sentence):
                unit_a, unit_b = match.group(2), match.group(4)
                if unit_a and unit_b and unit_a != unit_b:
                    continue
                unit = (unit_a or unit_b or "").lower()
                scale = SCALE.get(unit, 1.0)
                try:
                    first = float(match.group(1).replace(",", "")) * scale
                    second = float(match.group(3).replace(",", "")) * scale
                except ValueError:
                    continue
                if first <= 0:
                    continue
                window = sentence[max(0, match.start() - 120) : match.end() + 160]
                pct = None
                for pct_match in PCT_NEAR_RE.finditer(window):
                    pct = float(pct_match.group(1).replace("\u2212", "-"))
                    break
                if pct is None:
                    continue
                checked += 1
                recomputed = (second - first) / first * 100
                if abs(recomputed - pct) > config.PCT_TOLERANCE:
                    findings.append(
                        _finding(
                            "C1",
                            "warning",
                            chunk.indicator,
                            (
                                f"Văn bản nêu {pct:+.1f}% nhưng tính lại từ "
                                f"{first:,.1f} → {second:,.1f} là {recomputed:+.1f}%."
                            ),
                            [_evidence(version_id, chunk.page, sentence, second)],
                            suffix=f"{chunk.indicator}-{checked}",
                        )
                    )
    return findings, checked


def check_c2_share(version_id: str, chunks: list[Chunk]) -> tuple[list[Finding], int]:
    """C2: tính lại tỷ trọng part/total so với % nêu trong văn bản."""
    findings: list[Finding] = []
    checked = 0
    for chunk in chunks:
        amounts = [
            float(m.group(1).replace(",", "")) * SCALE[m.group(2).lower()]
            for m in AMOUNT_IN_TEXT_RE.finditer(chunk.text)
        ]
        if len(amounts) < 2:
            continue
        for sentence in SENTENCE_SPLIT.split(chunk.text):
            share_match = SHARE_RE.search(sentence)
            if not share_match:
                continue
            part_match = AMOUNT_IN_TEXT_RE.search(sentence)
            if not part_match:
                continue
            part = float(part_match.group(1).replace(",", "")) * SCALE[part_match.group(2).lower()]
            total = max(amounts)
            if part <= 0 or part >= total:
                continue
            checked += 1
            stated = float(share_match.group(1))
            recomputed = part / total * 100
            if abs(recomputed - stated) > config.SHARE_TOLERANCE:
                findings.append(
                    _finding(
                        "C2",
                        "warning",
                        chunk.indicator,
                        (
                            f"Tỷ trọng nêu {stated:.1f}% nhưng {part:,.1f}/{total:,.1f} "
                            f"= {recomputed:.1f}%."
                        ),
                        [_evidence(version_id, chunk.page, sentence, part)],
                        suffix=f"{chunk.indicator}-{checked}",
                    )
                )
    return findings, checked


def check_c3_sum(version_id: str, chunks: list[Chunk]) -> tuple[list[Finding], int]:
    """C3: tổng các thành phần so với tổng được nêu."""
    findings: list[Finding] = []
    checked = 0
    for chunk in chunks:
        if chunk.section != "storyline":
            continue
        totals: list[int] = []
        for sentence in SENTENCE_SPLIT.split(chunk.text):
            lowered = sentence.lower()
            if "did not" in lowered or "have not" in lowered or "no census" in lowered:
                totals.extend(int(m.group(1)) for m in TOTAL_COUNT_RE.finditer(sentence))
        if not totals:
            continue
        for sentence in SENTENCE_SPLIT.split(chunk.text):
            components = [int(m.group(1)) for m in COMPONENT_RE.finditer(sentence)]
            if len(components) < 3:
                continue
            checked += 1
            component_sum = sum(components)
            total = totals[0]
            if abs(component_sum - total) > config.SUM_TOLERANCE:
                findings.append(
                    _finding(
                        "C3",
                        "warning",
                        chunk.indicator,
                        (
                            f"Tổng thành phần {components} = {component_sum} "
                            f"nhưng văn bản nêu tổng là {total}."
                        ),
                        [_evidence(version_id, chunk.page, sentence, component_sum)],
                        suffix=f"{chunk.indicator}-{checked}",
                    )
                )
    return findings, checked


def check_c4_text_vs_chart(
    version_id: str, chunks: list[Chunk], claims: list[Claim], image_pages: list[int]
) -> tuple[list[Finding], int]:
    """C4: so sánh số liệu văn bản với biểu đồ/bảng trích xuất được."""
    findings: list[Finding] = []
    checked = 0
    buckets: dict[tuple, dict[str, list[Claim]]] = defaultdict(lambda: {"text": [], "chart": []})
    for claim in claims:
        key = (claim.indicator, claim.metric, claim.year, claim.group, claim.unit)
        buckets[key][claim.source_kind].append(claim)
    for key, parts in buckets.items():
        if not parts["text"] or not parts["chart"]:
            continue
        checked += 1
        for text_claim in parts["text"]:
            for chart_claim in parts["chart"]:
                base = abs(text_claim.value) or 1.0
                if abs(text_claim.value - chart_claim.value) / base > config.VALUE_REL_TOLERANCE:
                    findings.append(
                        _finding(
                            "C4",
                            "warning",
                            text_claim.indicator,
                            (
                                f"Văn bản nêu {text_claim.value:g} {text_claim.unit} nhưng "
                                f"biểu đồ/bảng nêu {chart_claim.value:g} {chart_claim.unit}."
                            ),
                            [
                                _evidence(text_claim.version_id, text_claim.page, text_claim.snippet, text_claim.value),
                                _evidence(chart_claim.version_id, chart_claim.page, chart_claim.snippet, chart_claim.value),
                            ],
                            suffix=f"{text_claim.claim_id}-{chart_claim.claim_id}",
                        )
                    )
    for page in image_pages:
        findings.append(
            _finding(
                "C4",
                "info",
                None,
                (
                    f"Trang {page} có biểu đồ dạng ảnh nên không trích xuất được số liệu; "
                    "chưa đối chiếu được văn bản với biểu đồ trên trang này."
                ),
                [_evidence(version_id, page, "Biểu đồ dạng ảnh (raster).")],
                suffix=f"{version_id}-p{page}",
            )
        )
    return findings, checked


def _significant(unit: str, a: float, b: float) -> bool:
    if unit == "%":
        return abs(a - b) > config.PCT_TOLERANCE
    base = max(abs(a), abs(b)) or 1.0
    return abs(a - b) / base > config.VALUE_REL_TOLERANCE


def check_c5_conflict(version_id: str, claims: list[Claim]) -> tuple[list[Finding], int]:
    """C5: hai tỷ lệ tăng/giảm khác nhau cho cùng đại lượng/năm/phạm vi.

    Chỉ so các claim thay đổi có hướng (%): đây là đại lượng so sánh được trực tiếp.
    """
    findings: list[Finding] = []
    checked = 0
    baseline_re = re.compile(
        r"(?:since|compared\s+(?:to|with)|up\s+from|down\s+from|from)\s+((?:19|20)\d{2})",
        re.IGNORECASE,
    )
    comparable = []
    for claim in claims:
        if not claim.metric.startswith("change:"):
            continue
        match = baseline_re.search(claim.snippet)
        if match and claim.year:
            references = [int(m.group(1)) for m in baseline_re.finditer(claim.snippet)]
            if any(abs(year - claim.year) > 1 for year in references):
                continue  # so với mốc nhiều năm trước: không cùng cơ sở
        comparable.append(claim)
    buckets: dict[tuple, list[Claim]] = defaultdict(list)
    for claim in comparable:
        buckets[(claim.indicator, claim.metric, claim.year, claim.group, claim.unit)].append(claim)
    for (indicator, metric, year, group, unit), group_claims in buckets.items():
        if len(group_claims) < 2:
            continue
        values = sorted({claim.value for claim in group_claims})
        if len(values) < 2:
            continue
        checked += 1
        low, high = values[0], values[-1]
        if not _significant(unit, low, high):
            continue
        evidence = [
            _evidence(claim.version_id, claim.page, claim.snippet, claim.value)
            for claim in group_claims[:4]
        ]
        findings.append(
            _finding(
                "C5",
                "warning",
                indicator,
                (
                    f"Cùng đại lượng '{metric}' năm {year or 'không rõ'}, phạm vi "
                    f"{group or 'toàn cầu'}: hồ sơ nêu {low:g} và {high:g} {unit}. "
                    "Không tự chọn một giá trị; có thể khác phạm vi hoặc định nghĩa."
                ),
                evidence,
                suffix=f"{indicator}-{metric}-{year}-{(group or 'all').replace(' ', '_')}-{unit.replace(' ', '_')}",
            )
        )
    return findings, checked


def check_c6_units(version_id: str, claims: list[Claim]) -> tuple[list[Finding], int]:
    """C6: đơn vị/thang đo bất thường."""
    findings: list[Finding] = []
    checked = 0
    for claim in claims:
        checked += 1
        anomaly = None
        if claim.unit == "%" and abs(claim.value) > 100 and not claim.metric.startswith("change:"):
            anomaly = f"giá trị {claim.value:g}% vượt 100%."
        elif claim.unit == "per 100" and claim.value > 100:
            anomaly = f"{claim.value:g} thuê bao/100 dân là bất thường."
        elif claim.unit == "USD billion" and 0 < abs(claim.value) < 0.1:
            anomaly = f"giá trị {claim.value:g} tỷ USD quá nhỏ so với nhãn 'USD billion'."
        if anomaly:
            findings.append(
                _finding(
                    "C6",
                    "warning",
                    claim.indicator,
                    f"Đơn vị/thang đo bất thường: {anomaly}",
                    [_evidence(claim.version_id, claim.page, claim.snippet, claim.value)],
                    suffix=claim.claim_id,
                )
            )
    return findings, checked


def check_c7_time_mismatch(version_id: str, claims: list[Claim]) -> tuple[list[Finding], int]:
    """C7: cùng chủ đề nhưng khác năm tham chiếu ở các chỉ tiêu khác nhau."""
    findings: list[Finding] = []
    buckets: dict[tuple, set[int]] = defaultdict(set)
    samples: dict[tuple, list[Claim]] = defaultdict(list)
    for claim in claims:
        if claim.metric.startswith("change:") or claim.year is None:
            continue
        key = (claim.metric, claim.group)
        buckets[key].add(claim.year)
        samples[key].append(claim)
    checked = 0
    for (metric, group), years in buckets.items():
        if len(years) < 2:
            continue
        indicators = {claim.indicator for claim in samples[(metric, group)]}
        if len(indicators) < 2:
            continue
        checked += 1
        evidence = [
            _evidence(claim.version_id, claim.page, claim.snippet, claim.value)
            for claim in samples[(metric, group)][:3]
        ]
        findings.append(
            _finding(
                "C7",
                "info",
                None,
                (
                    f"Đại lượng '{metric}' ({group or 'toàn cầu'}) xuất hiện với các năm "
                    f"{sorted(years)} ở nhiều chỉ tiêu; không so sánh trực tiếp."
                ),
                evidence,
                suffix=f"{version_id}-{metric}-{group or 'all'}",
            )
        )
    return findings, checked


def check_c8_coverage(version_id: str, chunks: list[Chunk], claims: list[Claim]) -> list[Finding]:
    """C8: độ phủ — chỉ tiêu không storyline, thiếu custodian."""
    findings: list[Finding] = []
    for chunk in chunks:
        if chunk.section == "no_storyline":
            findings.append(
                _finding(
                    "C8",
                    "info",
                    chunk.indicator,
                    (
                        f"Chỉ tiêu {chunk.indicator} không có storyline; hồ sơ chỉ nêu "
                        f"cơ quan phụ trách: {chunk.custodian or 'không ghi'}."
                    ),
                    [_evidence(version_id, chunk.page, chunk.text)],
                    suffix=f"{version_id}-{chunk.indicator}",
                )
            )
        if chunk.section in ("storyline", "table_or_chart") and not chunk.custodian:
            findings.append(
                _finding(
                    "C8",
                    "warning",
                    chunk.indicator,
                    f"Chỉ tiêu {chunk.indicator} thiếu dòng 'Custodian agency(ies)'.",
                    [_evidence(version_id, chunk.page, chunk.text[:160])],
                    suffix=f"{version_id}-{chunk.indicator}-custodian",
                )
            )
    if not claims:
        findings.append(
            _finding(
                "C8",
                "warning",
                None,
                "Không trích xuất được claim số liệu nào từ hồ sơ.",
                [],
                suffix=f"{version_id}-noclaims",
            )
        )
    return findings


def check_c9_versions(versions: list[VersionData]) -> list[Finding]:
    """C9: so sánh claim giữa hai phiên bản."""
    if len(versions) < 2:
        return []
    findings: list[Finding] = []

    def bucket(claims: list[Claim]) -> dict[tuple, list[Claim]]:
        mapping: dict[tuple, list[Claim]] = defaultdict(list)
        for claim in claims:
            mapping[(claim.indicator, claim.metric, claim.year, claim.group, claim.unit)].append(claim)
        return mapping

    first, second = versions[0], versions[1]
    map_first, map_second = bucket(first.claims), bucket(second.claims)
    for key in sorted(set(map_first) | set(map_second), key=str):
        indicator, metric, year, group, unit = key
        left = map_first.get(key, [])
        right = map_second.get(key, [])
        if left and right:
            left_values = sorted({claim.value for claim in left})
            right_values = sorted({claim.value for claim in right})
            if left_values != right_values:
                findings.append(
                    _finding(
                        "C9",
                        "warning",
                        indicator,
                        (
                            f"'{metric}' năm {year or 'không rõ'} ({group or 'toàn cầu'}): "
                            f"{first.version.version_id} = {left_values}, "
                            f"{second.version.version_id} = {right_values}."
                        ),
                        [
                            _evidence(first.version.version_id, left[0].page, left[0].snippet, left[0].value),
                            _evidence(second.version.version_id, right[0].page, right[0].snippet, right[0].value),
                        ],
                        suffix=f"{indicator}-{metric}-{year}-{(group or 'all').replace(' ', '_')}-{unit}",
                    )
                )
        elif right:
            findings.append(
                _finding(
                    "C9",
                    "info",
                    indicator,
                    f"'{metric}' ({year or 'không rõ'}) chỉ có ở {second.version.version_id} (mới thêm).",
                    [_evidence(second.version.version_id, right[0].page, right[0].snippet, right[0].value)],
                    suffix=f"{indicator}-{metric}-{year}-added",
                )
            )
        elif left:
            findings.append(
                _finding(
                    "C9",
                    "info",
                    indicator,
                    f"'{metric}' ({year or 'không rõ'}) chỉ có ở {first.version.version_id} (bị xóa).",
                    [_evidence(first.version.version_id, left[0].page, left[0].snippet, left[0].value)],
                    suffix=f"{indicator}-{metric}-{year}-removed",
                )
            )
    return findings


CHECK_LABELS = {
    "C1": "C1 — tính lại % tăng/giảm",
    "C2": "C2 — tính lại tỷ trọng",
    "C3": "C3 — tổng thành phần",
    "C4": "C4 — văn bản vs biểu đồ",
    "C5": "C5 — mâu thuẫn trong hồ sơ",
    "C6": "C6 — đơn vị bất thường",
    "C7": "C7 — lệch thời điểm",
    "C8": "C8 — độ phủ",
    "C9": "C9 — giữa hai phiên bản",
}


def run_all_checks(versions: list[VersionData]) -> tuple[list[Finding], dict[str, int], dict[str, list[dict]]]:
    """Chạy toàn bộ check, trả (findings, thống kê, bảng độ phủ)."""
    findings: list[Finding] = []
    stats: dict[str, int] = {}
    for data in versions:
        version_id = data.version.version_id
        checks = [
            ("C1", check_c1_growth(version_id, data.chunks)),
            ("C2", check_c2_share(version_id, data.chunks)),
            ("C3", check_c3_sum(version_id, data.chunks)),
            ("C4", check_c4_text_vs_chart(version_id, data.chunks, data.claims, data.version.image_pages)),
            ("C5", check_c5_conflict(version_id, data.claims)),
            ("C6", check_c6_units(version_id, data.claims)),
            ("C7", check_c7_time_mismatch(version_id, data.claims)),
        ]
        for name, (found, checked) in checks:
            findings.extend(found)
            stats[name] = stats.get(name, 0) + checked
        coverage = check_c8_coverage(version_id, data.chunks, data.claims)
        findings.extend(coverage)
        stats["C8"] = stats.get("C8", 0) + len(coverage)

    findings.extend(check_c9_versions(versions))
    stats["C9"] = sum(1 for f in findings if f.type == "C9")

    coverage_tables = {
        "by_indicator": [
            {
                "version_id": data.version.version_id,
                "indicator": chunk.indicator,
                "custodian": chunk.custodian,
                "section": chunk.section,
                "page": chunk.page,
                "claims": sum(1 for claim in data.claims if claim.indicator == chunk.indicator),
            }
            for data in versions
            for chunk in data.chunks
            if chunk.section == "no_storyline"
        ],
        "by_agency": [
            {"version_id": data.version.version_id, "custodian": agency, "claims": count}
            for data in versions
            for agency, count in claims_by_agency(data.claims).items()
        ],
        "missing_custodian": [
            {
                "version_id": data.version.version_id,
                "indicator": chunk.indicator,
                "page": chunk.page,
            }
            for data in versions
            for chunk in data.chunks
            if chunk.section == "no_storyline" and not chunk.custodian
        ],
    }
    return findings, stats, coverage_tables
