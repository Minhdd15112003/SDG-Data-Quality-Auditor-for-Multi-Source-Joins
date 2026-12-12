"""Cấu hình chung: đường dẫn, LLM, ngưỡng kiểm tra chất lượng."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")


def _env(*names: str, default: str = "") -> str:
    """Lấy biến môi trường đầu tiên có giá trị (bỏ nháy kép)."""
    for name in names:
        value = os.getenv(name)
        if value and value.strip():
            return value.strip().strip('"')
    return default


# --- LLM -------------------------------------------------------------------
API_KEY = _env("SUBQ_API_KEY", "AI_KEY")
BASE_URL = _env("SUBQ_BASE_URL", "AI_API", default="https://kiraai.vn/api/v1").rstrip("/")
MODEL = _env("SUBQ_MODEL", "MODEL_ID", default="subq-savant-1.4")
TEMPERATURE = 0.0
REQUEST_TIMEOUT = 60
MAX_RETRIES = 2
MAX_CONTEXT_CHUNKS = 6  # không bao giờ gửi nhiều hơn 6 chunk lên API

# --- Đường dẫn -------------------------------------------------------------
DATA_DIR = ROOT / "data"
EVAL_DIR = DATA_DIR / "eval"
OUTPUTS_DIR = ROOT / "outputs"
SUMMARY_DIR = OUTPUTS_DIR / "summaries"
AUDIT_LOG = OUTPUTS_DIR / "audit_log.jsonl"
EVAL_REPORT = OUTPUTS_DIR / "eval_report.md"
PII_SAMPLE = EVAL_DIR / "sample_pii.txt"
TEST_SET = EVAL_DIR / "test_set.json"


def default_pdf() -> Path:
    """PDF mặc định: dùng data/ nếu có, ngược lại dùng bản trong docs/."""
    for candidate in (
        DATA_DIR / "Extended-Report-2026_Goal-17.pdf",
        ROOT / "docs" / "Extended-Report-2026_Goal-17.pdf",
    ):
        if candidate.exists():
            return candidate
    return DATA_DIR / "Extended-Report-2026_Goal-17.pdf"


for _d in (DATA_DIR, EVAL_DIR, OUTPUTS_DIR, SUMMARY_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# --- Truy xuất -------------------------------------------------------------
DEFAULT_TOP_K = 6
MIN_TOP_SCORE = 2.0        # dưới ngưỡng -> coi như ngoài phạm vi
AMBIG_RATIO = 0.75         # điểm sát top-1 (>= 75%) thì coi là cùng hạng
AMBIG_INDICATORS = 3       # top-k trải trên >= 3 chỉ tiêu -> hỏi lại
MIN_QUERY_TERMS = 3        # số hạng nội dung tối thiểu (dưới ngưỡng -> hỏi lại)
FUZZY_CUTOFF = 0.70        # sửa lỗi chính tả tiếng Anh

# --- Kiểm tra chất lượng ---------------------------------------------------
PCT_TOLERANCE = 0.5        # điểm % cho phép lệch khi tính lại tăng/giảm
SUM_TOLERANCE = 0.6        # dung sai tổng thành phần
SHARE_TOLERANCE = 1.0      # điểm % cho tỷ trọng
VALUE_REL_TOLERANCE = 0.02  # 2% tương đối khi so hai giá trị
UNIT_RANGE_RATIO = 100.0   # chênh lệch độ lớn bất thường trong cùng metric

# --- Văn bản ---------------------------------------------------------------
MAX_QUOTE_WORDS = 25
CHUNK_MIN_WORDS = 120
CHUNK_MAX_WORDS = 220
CHUNK_OVERLAP_WORDS = 30
DRAFT_LABEL = "BẢN NHÁP - CHƯA ĐƯỢC NGƯỜI DUYỆT"
DISCLAIMER = "Nội dung do AI tóm tắt từ hồ sơ; không thay thế nguồn gốc"
