"""Trích claim số liệu bằng regex, ưu tiên độ chính xác."""
from __future__ import annotations

import re

from .models import Chunk, Claim

SCALE = {"million": 1e-3, "billion": 1.0, "trillion": 1e3}
AMOUNT_RE = re.compile(
    r"(?:USD|US\$|\$)\s*(\d{1,3}(?:,\d{3})*(?:\.\d+)?|\d+(?:\.\d+)?)\s*(million|billion|trillion)\b",
    re.IGNORECASE,
)
PCT_RE = re.compile(
    r"(?<![\w.])([+\-\u2212]?\d+(?:\.\d+)?)\s*(?:%|per\s*cent\b|percent\b)", re.IGNORECASE
)
PER100_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:subscriptions\s+)?per\s+100", re.IGNORECASE)
COUNT_RE = re.compile(r"(\d{1,3})\s+(countries|economies|members)\b", re.IGNORECASE)
YEAR_RE = re.compile(r"\b(19\d{2}|20\d{2})\b")
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+|(?<=[a-z])\.(?=[A-Z])")
PROVIDER_RE = re.compile(
    r"\b(Germany|France|Japan|United Kingdom|United States|Korea|Denmark|Luxembourg|"
    r"Norway|Sweden|India|China|Mexico|Philippines|Pakistan|Egypt|Bangladesh|Türkiye|Turkey|"
    r"EU Institutions|European Union)\b"
)

NEGATIVE_RE = re.compile(
    r"\b(fell|fall|falling|declin\w*|decreas\w*|drop\w*|reduc\w*|cut\w*|negative)\b", re.IGNORECASE
)
POSITIVE_RE = re.compile(
    r"\b(grew|grow\w*|increas\w*|rose|rise|rising|up|rebound\w*|gain\w*|surge\w*)\b",
    re.IGNORECASE,
)
CHANGE_VERB = (
    r"(?:grew|grow\w*|increas\w*|rose|rise|rising|rebound\w*|gain\w*|surge\w*|"
    r"fell|fall|falling|declin\w*|decreas\w*|drop\w*|reduc\w*|cut\w*)"
)
CHANGE_RE = re.compile(
    rf"\b(?P<verb>{CHANGE_VERB})\s+(?:by\s+)?(?:nearly\s+|about\s+|around\s+|over\s+)?"
    r"(?P<val>\d+(?:\.\d+)?)\s*(?:%|per\s*cent\b|percent\b)",
    re.IGNORECASE,
)
CHANGE_AFTER_RE = re.compile(
    r"(?P<val>\d+(?:\.\d+)?)\s*(?:%|per\s*cent\b|percent\b)\s+"
    r"(?P<verb>increase|decline|decrease|growth|fall|rise|drop|reduction|contraction)\b",
    re.IGNORECASE,
)
SIGNED_PCT_RE = re.compile(
    r"(?P<sign>[+\-\u2212])\s?(?P<val>\d+(?:\.\d+)?)\s*(?:%|per\s*cent\b|percent\b)"
)
CHANGE_OF_RE = re.compile(
    r"\b(?:increase|decline|decrease|growth|rise|fall|drop|reduction)\s+of\s+"
    r"(?P<val>\d+(?:\.\d+)?)\s*(?:%|per\s*cent\b|percent\b)",
    re.IGNORECASE,
)
DEFAULT_METRIC: dict[str, str] = {
    "17.1.1": "government_revenue",
    "17.1.2": "domestic_budget",
    "17.2.1": "oda_total",
    "17.3.1": "tossd_total",
    "17.3.2": "remittances",
    "17.4.1": "external_debt",
    "17.5.1": "ofdi_mechanisms",
    "17.6.1": "fixed_broadband",
    "17.7.1": "est_trade",
    "17.8.1": "internet_use",
    "17.9.1": "odf_technical",
    "17.10.1": "tariff",
    "17.11.1": "exports_share",
    "17.12.1": "tariff",
    "17.13.1": "macroeconomic_dashboard",
    "17.14.1": "policy_coherence",
    "17.15.1": "results_frameworks",
    "17.16.1": "development_effectiveness",
    "17.17.1": "ppp_infrastructure",
    "17.18.1": "odin_score",
    "17.18.2": "statistics_legislation",
    "17.18.3": "statistics_plan",
    "17.19.1": "statistics_funding",
    "17.19.2": "census",
}
COMPARE_BEFORE_RE = re.compile(
    r"(compared\s+(to|with)|over|since|from|than|up\s+from|down\s+from)\s*$", re.IGNORECASE
)

GROUPS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"least developed|\bLDCs?\b", re.I), "LDC"),
    (re.compile(r"small island|\bSIDS\b", re.I), "SIDS"),
    (re.compile(r"landlocked|\bLLDCs?\b", re.I), "LLDC"),
    (re.compile(r"lower-middle-income|\bLMICs?\b", re.I), "LMIC"),
    (re.compile(r"upper-middle-income|\bUMICs?\b", re.I), "UMIC"),
    (re.compile(r"low-income|\bLICs?\b", re.I), "LIC"),
    (re.compile(r"high-income|\bHICs?\b", re.I), "HIC"),
    (re.compile(r"sub-saharan africa", re.I), "Sub-Saharan Africa"),
    (re.compile(r"latin america and the caribbean", re.I), "Latin America and the Caribbean"),
    (re.compile(r"eastern and south-eastern asia", re.I), "Eastern and South-Eastern Asia"),
    (re.compile(r"central and southern asia", re.I), "Central and Southern Asia"),
    (re.compile(r"northern africa and western asia", re.I), "Northern Africa and Western Asia"),
    (re.compile(r"europe and (northern america|north america)", re.I), "Europe and Northern America"),
    (re.compile(r"oceania", re.I), "Oceania"),
    (re.compile(r"\bG7\b"), "G7"),
    (re.compile(r"\bDAC\b"), "DAC"),
    (re.compile(r"\bIDA[- ]eligible\b", re.I), "IDA"),
]

# Thứ tự quan trọng: cụm cụ thể đứng trước cụm chung.
METRIC_LEXICON: list[tuple[re.Pattern, str]] = [
    (re.compile(r"humanitarian", re.I), "humanitarian_assistance"),
    (re.compile(r"refugee", re.I), "refugee_costs"),
    (re.compile(r"debt relief", re.I), "debt_relief"),
    (re.compile(r"private sector instruments?", re.I), "private_sector_instruments"),
    (re.compile(r"sovereign loans?", re.I), "sovereign_loans"),
    (re.compile(r"world bank|regional development banks|core support|core contributions", re.I), "core_contributions"),
    (re.compile(r"multilateral oda", re.I), "multilateral_oda"),
    (re.compile(r"bilateral oda", re.I), "bilateral_oda"),
    (re.compile(r"ukraine", re.I), "oda_ukraine"),
    (re.compile(r"(total oda|oda by member countries|net official development assistance)", re.I), "oda_total"),
    (re.compile(r"oda/gni|share of gni|\bgni\b", re.I), "oda_gni"),
    (re.compile(r"non-concessional", re.I), "nonconcessional_loans"),
    (re.compile(r"concessional loans", re.I), "concessional_loans"),
    (re.compile(r"remittance", re.I), "remittances"),
    (re.compile(r"external debt", re.I), "external_debt"),
    (re.compile(r"interest payments", re.I), "interest_payments"),
    (re.compile(r"debt service", re.I), "debt_service"),
    (re.compile(r"grants", re.I), "grants"),
    (re.compile(r"fixed[- ]broadband|subscriptions per 100", re.I), "fixed_broadband"),
    (re.compile(r"internet", re.I), "internet_use"),
    (re.compile(r"gender parity", re.I), "gender_parity"),
    (re.compile(r"census", re.I), "census"),
    (re.compile(r"\bodin\b", re.I), "odin_score"),
    (re.compile(r"statistic", re.I), "statistics_funding"),
    (re.compile(r"results framework", re.I), "results_frameworks"),
    (re.compile(r"policy coherence", re.I), "policy_coherence"),
    (re.compile(r"technical co-?operation|capacity building", re.I), "odf_technical"),
    (re.compile(r"\bofdi\b|outward foreign direct investment", re.I), "ofdi_mechanisms"),
    (re.compile(r"environmentally sound|\bests?\b", re.I), "est_trade"),
    (re.compile(r"tariff", re.I), "tariff"),
    (re.compile(r"exports", re.I), "exports_share"),
    (re.compile(r"official resources", re.I), "official_resources"),
    (re.compile(r"private finance|\bmpf\b", re.I), "mpf"),
    (re.compile(r"tossd|official and private resources", re.I), "tossd_total"),
]


METRIC_OVERRIDES: list[tuple[str, str, int]] = [
    ("interest payments", "interest_payments", 80),
    ("debt servicing", "debt_service", 80),
]


def _group(text: str) -> str | None:
    for pattern, label in GROUPS:
        if pattern.search(text):
            return label
    return None


def _metric(text: str) -> str | None:
    for pattern, label in METRIC_LEXICON:
        if pattern.search(text):
            return label
    return None


def _metric_at(text: str, position: int, max_distance: int = 90) -> str | None:
    """Metric gần nhất với vị trí số liệu (tránh gán nhầm cả câu)."""
    for phrase, label, near in METRIC_OVERRIDES:
        for match in re.finditer(phrase, text, re.IGNORECASE):
            if abs(position - match.start()) <= near:
                return label
    best: tuple[int, str] | None = None
    for pattern, label in METRIC_LEXICON:
        for match in pattern.finditer(text):
            distance = position - match.end() if match.end() <= position else match.start() - position
            distance = abs(distance)
            if best is None or distance < best[0]:
                best = (distance, label)
    if best and best[0] <= max_distance:
        return best[1]
    return None


def _claim_year(sentence: str, fallback: int | None) -> int | None:
    """Năm của số liệu: bỏ qua năm trong ngoặc hoặc chỉ là mốc so sánh."""
    for match in YEAR_RE.finditer(sentence):
        prefix = sentence[max(0, match.start() - 28) : match.start()]
        before = sentence[: match.start()]
        inside_parentheses = before.count("(") > before.count(")")
        if inside_parentheses or COMPARE_BEFORE_RE.search(prefix):
            continue
        return int(match.group(0))
    return fallback


def _change_values(sentence: str) -> list[tuple[float, int]]:
    """Các cặp (giá trị % có dấu, vị trí) từ câu diễn đạt tăng/giảm.

    Bỏ qua câu liệt kê nhiều chủ thể ("respectively") và số liệu của một nhà cung cấp cụ thể.
    """
    if "respectively" in sentence.lower():
        return []
    exclusion = sentence.lower().find("excluding")
    values: list[tuple[float, int]] = []
    for match in CHANGE_RE.finditer(sentence):
        value = float(match.group("val"))
        values.append((-value if NEGATIVE_RE.search(match.group("verb")) else value, match.start()))
    for match in CHANGE_AFTER_RE.finditer(sentence):
        value = float(match.group("val"))
        values.append((-value if NEGATIVE_RE.search(match.group("verb")) else value, match.start()))
    for match in SIGNED_PCT_RE.finditer(sentence):
        value = float(match.group("val"))
        values.append((-value if match.group("sign") in "-\u2212" else value, match.start()))
    for match in CHANGE_OF_RE.finditer(sentence):
        values.append((float(match.group("val")), match.start()))
    result: list[tuple[float, int]] = []
    for value, position in values:
        if exclusion >= 0 and position > exclusion:
            continue
        window = sentence[max(0, position - 110) : position + 110]
        if PROVIDER_RE.search(window):
            continue
        result.append((value, position))
    return result


def _snippet(sentence: str) -> str:
    sentence = sentence.strip()
    return sentence if len(sentence) <= 400 else sentence[:397] + "..."


def _majority_year(text: str) -> int | None:
    """Năm xuất hiện nhiều nhất trong chunk (bỏ năm trong ngoặc/mốc so sánh)."""
    counts: dict[int, int] = {}
    for match in YEAR_RE.finditer(text):
        prefix = text[max(0, match.start() - 28) : match.start()]
        before = text[: match.start()]
        if before.count("(") > before.count(")") or COMPARE_BEFORE_RE.search(prefix):
            continue
        year = int(match.group(0))
        counts[year] = counts.get(year, 0) + 1
    if not counts:
        return None
    return sorted(counts.items(), key=lambda item: (-item[1], -item[0]))[0][0]


def claims_from_chunks(chunks: list[Chunk]) -> list[Claim]:
    """Trích claim từ chunk; bỏ qua chunk meta/toc."""
    claims: list[Claim] = []
    seen: set[tuple] = set()
    counter = 0
    for chunk in chunks:
        if chunk.section in ("meta", "toc"):
            continue
        source_kind = "chart" if chunk.section == "table_or_chart" else "text"
        majority_year = _majority_year(chunk.text)
        default_metric = DEFAULT_METRIC.get(chunk.indicator or "")
        for sentence in SENTENCE_RE.split(chunk.text):
            year = _claim_year(sentence, majority_year)
            group = _group(sentence)
            metric = _metric(sentence) or default_metric
            snippet = _snippet(sentence)
            found: list[tuple[float, str, str | None]] = []
            for match in AMOUNT_RE.finditer(sentence):
                value = float(match.group(1).replace(",", "")) * SCALE[match.group(2).lower()]
                found.append((round(value, 4), "USD billion", _metric_at(sentence, match.start()) or metric))
            for match in PCT_RE.finditer(sentence):
                found.append((float(match.group(1).replace("\u2212", "-")), "%", metric))
            for match in PER100_RE.finditer(sentence):
                if "per 100" in sentence.lower():
                    found.append((float(match.group(1)), "per 100", metric or "fixed_broadband"))
            for match in COUNT_RE.finditer(sentence):
                found.append((float(match.group(1)), "count", _metric_at(sentence, match.start()) or metric))
            # claim thay đổi % có hướng: chỉ nhận khi metric được nêu rõ gần đó
            for signed, position in _change_values(sentence):
                base_metric = _metric_at(sentence, position, max_distance=110)
                if base_metric:
                    found.append((round(signed, 2), "%", f"change:{base_metric}"))
            for value, unit, metric_name in found:
                if not metric_name:
                    continue
                key = (chunk.indicator, metric_name, value, unit, year, group)
                if key in seen:
                    continue
                seen.add(key)
                counter += 1
                claims.append(
                    Claim(
                        claim_id=f"{chunk.version_id}-c{counter}",
                        version_id=chunk.version_id,
                        indicator=chunk.indicator,
                        metric=metric_name,
                        value=value,
                        unit=unit,
                        year=year,
                        group=group,
                        source_kind=source_kind,
                        custodian=chunk.custodian,
                        page=chunk.page,
                        snippet=snippet,
                    )
                )
    return claims


def claims_by_agency(claims: list[Claim]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for claim in claims:
        key = claim.custodian or "không rõ"
        counts[key] = counts.get(key, 0) + 1
    return dict(sorted(counts.items(), key=lambda item: item[1], reverse=True))
