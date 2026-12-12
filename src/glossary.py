"""Từ điển SDG 17 Việt -> Anh + ánh xạ mã chỉ tiêu sang từ khóa."""
from __future__ import annotations

import re

# Từ khóa tiếng Việt (dài trước để thay cụm trước từ ngắn).
VI_EN: dict[str, str] = {
    "hỗ trợ phát triển chính thức": "official development assistance ODA",
    "viện trợ phát triển chính thức": "official development assistance ODA",
    "viện trợ nhân đạo": "humanitarian assistance",
    "chi phí người tị nạn": "in-donor refugee costs",
    "tài chính phát triển": "development finance",
    "nguồn lực tài chính": "financial resources",
    "huy động nguồn lực": "resources mobilised",
    "kiều hối": "remittances remittance flows",
    "chuyển tiền": "remittance",
    "nợ": "debt",
    "nợ nước ngoài": "external debt",
    "nợ công": "public debt",
    "dịch vụ nợ": "debt service",
    "trả nợ": "debt service payments",
    "lãi trả nợ": "interest payments",
    "tái cơ cấu nợ": "debt restructuring",
    "giảm nợ": "debt relief",
    "vay ưu đãi": "concessional loans",
    "vay không ưu đãi": "non-concessional loans",
    "đầu tư trực tiếp nước ngoài": "foreign direct investment FDI",
    "đầu tư ra nước ngoài": "outward foreign direct investment OFDI",
    "hợp tác nam-nam": "South-South cooperation",
    "hợp tác bắc-nam": "North-South cooperation",
    "hợp tác ba bên": "triangular cooperation",
    "hỗ trợ kỹ thuật": "technical cooperation",
    "năng lực thống kê": "statistical capacity",
    "hệ thống thống kê quốc gia": "national statistical system",
    "tổng điều tra dân số": "population and housing census",
    "tổng điều tra": "population housing census",
    "đăng ký khai sinh": "birth registration",
    "đăng ký khai tử": "death registration",
    "băng thông rộng cố định": "fixed broadband subscriptions",
    "băng thông rộng di động": "mobile broadband",
    "người dùng internet": "individuals using the Internet",
    "truy cập internet": "Internet use",
    "sử dụng internet": "Internet use",
    "thuê bao": "subscriptions",
    "trên 100 dân": "per 100 inhabitants",
    "khoảng cách giới": "gender parity",
    "bình đẳng giới": "gender equality gender parity",
    "nước kém phát triển nhất": "least developed countries LDC",
    "quốc đảo nhỏ đang phát triển": "small island developing States SIDS",
    "nước đang phát triển không giáp biển": "landlocked developing countries LLDC",
    "nước thu nhập trung bình thấp": "lower-middle-income countries LMIC",
    "nước thu nhập trung bình cao": "upper-middle-income countries UMIC",
    "nước thu nhập thấp": "low-income countries LIC",
    "nước thu nhập cao": "high-income countries HIC",
    "ldc": "least developed countries LDC",
    "sids": "small island developing states SIDS",
    "lldc": "landlocked developing countries LLDC",
    "lmic": "lower-middle-income countries LMIC",
    "umic": "upper-middle-income countries UMIC",
    "odin": "ODIN statistical capacity",
    "châu phi hạ sahara": "Sub-Saharan Africa",
    "châu đại dương": "Oceania",
    "mỹ latinh và caribe": "Latin America and the Caribbean",
    "đông và đông nam á": "Eastern and South-Eastern Asia",
    "đông nam á": "South-Eastern Asia",
    "nam á": "Southern Asia",
    "trung á": "Central Asia",
    "bắc phi và tây á": "Northern Africa and Western Asia",
    "châu âu và bắc mỹ": "Europe and Northern America",
    "nhóm g7": "G7",
    "tổng sản phẩm quốc nội": "gross domestic product GDP",
    "thu nhập quốc dân": "gross national income GNI",
    "nhà tài trợ": "provider donor",
    "lớn nhất": "largest",
    "giảm": "decline fell decrease",
    "tăng": "increase grew rise",
    "bao nhiêu": "how much",
    "bao nhiêu phần trăm": "percentage how much",
    "tỷ lệ": "rate share percentage",
    "phần trăm": "per cent percentage",
    "tỷ đô la": "billion USD",
    "triệu đô la": "million USD",
    "nghìn tỷ": "trillion",
    "dân số": "population",
    "quốc gia": "countries",
    "nước nào": "which country",
    "khu vực": "region",
    "chính sách": "policy",
    "nhất quán chính sách": "policy coherence",
    "hiệu quả viện trợ": "development effectiveness",
    "quan hệ đối tác": "partnership",
    "khu vực tư nhân": "private sector",
    "thuế": "tax revenue",
    "ngân sách": "budget",
    "thương mại": "trade",
    "thuế quan": "tariff",
    "công nghệ": "technology",
    "công nghệ thân thiện môi trường": "environmentally sound technologies EST",
    "biến đổi khí hậu": "climate",
    "điều tra": "census survey",
    "dữ liệu": "data",
    "thống kê": "statistics statistical",
    "báo cáo": "report reporting",
    "tiến bộ": "progress",
    "theo dõi": "monitoring monitor",
    "hiệu quả": "effectiveness effective",
    "khung": "framework",
    "kết quả": "results",
    "y tế": "health",
    "điểm": "score",
    "tài trợ": "funding support",
    "cam kết": "commitment",
    "giới": "gender",
    "phụ nữ": "women",
    "việc làm": "employment",
    "hộ gia đình": "households",
    "khu vực đồng euro": "euro area",
    "châu phi": "Africa",
    "châu á": "Asia",
    # từ hỏi / khái niệm thường gặp
    "quy mô": "size",
    "thực tế": "actual",
    "thực": "true actual",
    "ước tính": "estimated",
    "dự báo": "projected outlook",
    "xu hướng": "trend",
    "mức": "level",
    "tổng": "total",
    "thay đổi": "change",
    "tăng trưởng": "growth",
    "bình quân": "average",
    "trung bình": "average",
    "so sánh": "compare",
    "khác nhau": "differ",
    "mâu thuẫn": "conflict contradict",
    "chưa chắc chắn": "uncertain",
    "tranh luận": "debated",
    "phạm vi": "coverage",
    "chiếm": "share accounted",
    "đóng góp": "contribution",
    # quốc gia thường xuất hiện trong hồ sơ
    "đức": "Germany",
    "hoa kỳ": "United States",
    "mỹ": "United States",
    "anh": "United Kingdom",
    "pháp": "France",
    "nhật bản": "Japan",
    "trung quốc": "China",
    "ấn độ": "India",
    "mexico": "Mexico",
    "philippines": "Philippines",
    "ukraine": "Ukraine",
    "nga": "Russia",
    "đan mạch": "Denmark",
    "na uy": "Norway",
    "thụy điển": "Sweden",
}

# Mã chỉ tiêu -> từ khóa bổ sung cho BM25.
INDICATOR_KEYWORDS: dict[str, str] = {
    "17.1.1": "government revenue GDP tax",
    "17.1.2": "domestic budget domestic taxes",
    "17.2.1": "ODA official development assistance GNI donors DAC",
    "17.3.1": "financial resources TOSSD South-South loans grants",
    "17.3.2": "remittances GDP inflows",
    "17.4.1": "debt service external debt interest exports",
    "17.5.1": "investment promotion regimes OFDI",
    "17.6.1": "fixed broadband subscriptions inhabitants",
    "17.7.1": "environmentally sound technologies funding trade EST",
    "17.8.1": "individuals using the Internet gender parity",
    "17.9.1": "official development assistance technical cooperation capacity building",
    "17.10.1": "weighted tariff average trade",
    "17.11.1": "developing countries share global exports",
    "17.12.1": "weighted average tariffs least developed market access",
    "17.13.1": "macroeconomic dashboard stability",
    "17.14.1": "policy coherence mechanisms countries",
    "17.15.1": "country-owned results frameworks planning tools",
    "17.16.1": "multi-stakeholder development effectiveness monitoring",
    "17.17.1": "public-private partnerships infrastructure",
    "17.18.1": "statistical capacity ODIN health data",
    "17.18.2": "national statistical legislation fundamental principles",
    "17.18.3": "national statistical plan funded implementation",
    "17.19.1": "resources statistical capacity funding statistics",
    "17.19.2": "population housing census birth registration",
}

INDICATOR_CODES = sorted(INDICATOR_KEYWORDS)
CODE_RE = re.compile(r"\b17\.\d{1,2}\.\d\b")

# Từ khóa chung, không đủ để suy ra một chỉ tiêu cụ thể.
GENERIC_KEYWORDS = {
    "rate", "share", "percentage", "country", "countries", "developing",
    "developed", "least", "small", "island", "state", "states", "global",
    "world", "data", "level", "total", "report", "reporting", "progress",
    "framework", "results", "score", "increase", "decrease", "average",
    "change", "region", "indicators", "tools",
}
_TOKEN_CODES: dict[str, set[str]] = {}
for _code, _words in INDICATOR_KEYWORDS.items():
    for _word in _words.lower().split():
        if len(_word) > 3:
            _TOKEN_CODES.setdefault(_word, set()).add(_code)
            if _word.endswith("s"):
                _TOKEN_CODES.setdefault(_word[:-1], set()).add(_code)
STRONG_KEYWORDS = {
    token
    for token, codes in _TOKEN_CODES.items()
    if len(codes) == 1 and token not in GENERIC_KEYWORDS
}

# Từ vựng để nhận biết câu hỏi có thuộc phạm vi SDG 17 hay không.
_DOMAIN_WORDS = {
    "oda", "remittance", "remittances", "debt", "loan", "loans", "grant", "grants",
    "internet", "broadband", "census", "statistics", "statistical", "statistic",
    "tariff", "tariffs", "trade", "export", "exports", "investment", "fdi", "ofdi",
    "cooperation", "partnership", "partnerships", "policy", "coherence", "budget",
    "tax", "revenue", "aid", "donor", "donors", "gni", "gdp", "ldc", "sids", "lldc",
    "lic", "lmic", "umic", "hic", "oecd", "dac", "unctad", "itu", "unep", "paris21",
    "unsd", "world", "bank", "imf", "wto", "tossd", "ssc", "infrastructure",
    "technology", "technologies", "gender", "parity", "capacity", "census",
    "remittance", "migrant", "migration", "humanitarian", "refugee", "population",
}
_DOMAIN_WORDS.update(
    word.lower()
    for value in INDICATOR_KEYWORDS.values()
    for word in value.split()
)
_DOMAIN_WORDS.update(
    word.lower()
    for value in VI_EN.values()
    for word in value.split()
    if len(word) > 2
)
DOMAIN_WORDS = _DOMAIN_WORDS

_PATTERN = re.compile(
    "|".join(re.escape(k) for k in sorted(VI_EN, key=len, reverse=True)),
    re.IGNORECASE,
)


def expand_query(text: str) -> str:
    """Dịch cụm tiếng Việt sang từ khóa tiếng Anh, giữ nguyên phần còn lại."""
    return _PATTERN.sub(lambda m: f" {VI_EN[m.group(0).lower()]} ", text)


def indicator_hint(text: str) -> str | None:
    """Trả về mã chỉ tiêu đầu tiên xuất hiện trong câu hỏi."""
    found = CODE_RE.findall(text)
    return found[0] if found else None


def keyword_hint(text: str) -> str | None:
    """Suy ra chỉ tiêu từ từ khóa (khi câu hỏi không ghi mã).

    Chỉ nhận khi một chỉ tiêu khớp >= 2 từ khóa riêng và hơn hẳn các mã khác.
    """
    tokens = set(re.findall(r"[a-z0-9.]+", text.lower()))
    tokens |= {token[:-1] for token in tokens if len(token) > 4 and token.endswith("s")}
    scores: dict[str, int] = {}
    for code, words in INDICATOR_KEYWORDS.items():
        keyword_set = {word for word in words.lower().split() if len(word) > 2}
        keyword_set |= {
            word[:-1] for word in keyword_set if len(word) > 4 and word.endswith("s")
        }
        matched = (keyword_set & tokens) - GENERIC_KEYWORDS
        score = len(matched)
        score += 2 * len(matched & STRONG_KEYWORDS)
        if score:
            scores[code] = score
    if not scores:
        return None
    ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
    if ranked[0][1] < 2:
        return None
    if len(ranked) > 1 and ranked[1][1] >= ranked[0][1]:
        return None
    return ranked[0][0]


def indicator_options() -> dict[str, str]:
    """Nhãn ngắn (mã + từ khóa) cho các lựa chọn làm rõ."""
    return {code: " ".join(words.split()[:5]) for code, words in INDICATOR_KEYWORDS.items()}
