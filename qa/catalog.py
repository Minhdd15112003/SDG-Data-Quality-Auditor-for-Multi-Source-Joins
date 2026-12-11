"""Catalog thông báo lỗi cố định — nguồn duy nhất sinh câu chữ hiển thị.

AI không được viết message; mọi Issue đều đi qua ``render`` để cùng một lỗi
luôn cho cùng một ``message_key`` và cùng một câu thông báo.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

TEMPLATE_VERSION = "1"


@dataclass(frozen=True)
class Template:
    id: str
    type: str
    rule: str
    message: str
    suggestion: str
    required: tuple[str, ...]


@dataclass(frozen=True)
class Rendered:
    explanation: str
    suggestion: str
    message_key: str
    template_id: str


TEMPLATES: dict[str, Template] = {
    "missing_period": Template(
        id="missing_period",
        type="missing_period",
        rule="R1",
        message=(
            "Nguồn {source} không có kỳ {period} cho {geo_name}, "
            "trong khi nguồn {counterpart} có."
        ),
        suggestion=(
            "Bổ sung kỳ còn thiếu hoặc đánh dấu 'không có số liệu' có kiểm soát."
        ),
        required=("source", "period", "geo_name", "counterpart"),
    ),
    "unit_mismatch_unknown": Template(
        id="unit_mismatch_unknown",
        type="unit_mismatch",
        rule="R2",
        message="Không nhận diện được đơn vị: A='{unit_a}', B='{unit_b}'.",
        suggestion=(
            "Khai báo đơn vị rõ ràng (% hoặc tỉ lệ 0–1) trước khi ghép."
        ),
        required=("unit_a", "unit_b"),
    ),
    "unit_mismatch_table": Template(
        id="unit_mismatch_table",
        type="unit_mismatch",
        rule="R2",
        message=(
            "Đơn vị khác nhau: A='{unit_a}', B='{unit_b}'. "
            "Giá trị A kỳ vọng gấp {factor} lần B."
        ),
        suggestion="Quy đổi B sang đơn vị của A (nhân {factor}) trước khi so sánh.",
        required=("unit_a", "unit_b", "factor"),
    ),
    "unit_mismatch_geo_ratio": Template(
        id="unit_mismatch_geo_ratio",
        type="unit_mismatch",
        rule="R2",
        message=(
            "Tỉ lệ giá trị A/B của {geo_name} là {ratio}, trong khi kỳ vọng "
            "{factor} theo đơn vị. Có thể một nguồn dùng đơn vị khác cho riêng "
            "địa phương này."
        ),
        suggestion=(
            "Kiểm tra lại đơn vị từng dòng của địa phương trước khi quy đổi."
        ),
        required=("geo_name", "ratio", "factor"),
    ),
    "unit_mismatch_geo_row": Template(
        id="unit_mismatch_geo_row",
        type="unit_mismatch",
        rule="R2",
        message=(
            "{geo_name} có giá trị {value} nhưng cột đơn vị ghi '{unit}' — "
            "giá trị vượt miền hợp lệ của đơn vị này."
        ),
        suggestion=(
            "Đối chiếu lại đơn vị của dòng này; quy đổi hoặc sửa nhãn đơn vị."
        ),
        required=("geo_name", "value", "unit"),
    ),
    "key_mismatch_unmapped": Template(
        id="key_mismatch_unmapped",
        type="key_mismatch",
        rule="R3",
        message=(
            "Không nhận diện được địa phương '{name}' ({count} dòng)."
        ),
        suggestion=(
            "Bổ sung địa phương vào provinces.csv hoặc sửa tên trong bảng."
        ),
        required=("name", "count"),
    ),
    "key_mismatch_fuzzy": Template(
        id="key_mismatch_fuzzy",
        type="key_mismatch",
        rule="R3",
        message=(
            "Tên '{geo_raw}' không khớp chính xác, đã ghép mờ thành "
            "'{geo_name}' (độ giống {score_pct})."
        ),
        suggestion="Xác nhận lại tên địa phương trong nguồn gốc.",
        required=("geo_raw", "geo_name", "score_pct"),
    ),
    "key_mismatch_one_sided": Template(
        id="key_mismatch_one_sided",
        type="key_mismatch",
        rule="R3",
        message=(
            "{geo_name} ({geo_code}) có {count} dòng ở nguồn {source} "
            "nhưng không có dòng nào ở nguồn {other_source}."
        ),
        suggestion=(
            "Kiểm tra mã/tên địa phương hoặc bổ sung dữ liệu cho nguồn "
            "{other_source}."
        ),
        required=("geo_name", "geo_code", "count", "source", "other_source"),
    ),
    "duplicate_key": Template(
        id="duplicate_key",
        type="duplicate_key",
        rule="R4",
        message=(
            "Khoá ({geo_code}, {period}) xuất hiện {copies} lần; "
            "đang dùng dòng đầu tiên (dòng {first_row})."
        ),
        suggestion="Xác nhận bản ghi đúng; loại bỏ hoặc đánh dấu bản trùng.",
        required=("geo_code", "period", "copies", "first_row"),
    ),
    "implausible_value": Template(
        id="implausible_value",
        type="implausible_value",
        rule="R5",
        message=(
            "Giá trị {value} nằm ngoài khoảng [{lo}, {hi}] của đơn vị "
            "'{unit}'."
        ),
        suggestion=(
            "Đối chiếu lại số gốc; có thể nhập sai dấu thập phân hoặc sai đơn vị."
        ),
        required=("value", "lo", "hi", "unit"),
    ),
    "trend_deviation": Template(
        id="trend_deviation",
        type="trend_deviation",
        rule="R8",
        message=(
            "Giá trị {value} của {geo_name} năm {period} lệch khỏi xu hướng "
            "kỳ vọng {expected} (residual {residual})."
        ),
        suggestion=(
            "Kiểm tra lại số gốc của kỳ này; có thể nhập nhầm hoặc dùng "
            "nguồn khác phiên bản."
        ),
        required=("geo_name", "period", "value", "expected", "residual"),
    ),
    "value_mismatch": Template(
        id="value_mismatch",
        type="value_mismatch",
        rule="R9",
        message=(
            "Sau quy đổi đơn vị, {geo_name} kỳ {period} lệch {diff_pct} giữa "
            "hai nguồn (A={value_a}, B={value_b}, kỳ vọng A={expected_a}); "
            "dung sai {tol_pct}."
        ),
        suggestion=(
            "Đối chiếu phiên bản/ngày chốt số của hai nguồn; xác nhận giá trị đúng."
        ),
        required=(
            "geo_name", "period", "value_a", "value_b", "expected_a",
            "diff_pct", "tol_pct",
        ),
    ),
}

# Template mặc định khi chỉ biết type (dùng cho AI proposal).
DEFAULT_BY_TYPE = {
    "missing_period": "missing_period",
    "unit_mismatch": "unit_mismatch_unknown",
    "key_mismatch": "key_mismatch_unmapped",
    "duplicate_key": "duplicate_key",
    "implausible_value": "implausible_value",
    "trend_deviation": "trend_deviation",
    "value_mismatch": "value_mismatch",
}

TYPES = tuple(DEFAULT_BY_TYPE)


def fmt_num(value) -> str:
    """Định dạng số duy nhất cho mọi message."""
    if value is None:
        return "-"
    if isinstance(value, str):
        return value.strip()
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if number.is_integer():
        return str(int(number))
    return f"{number:.3g}"


def fmt_pct(value) -> str:
    try:
        return f"{float(value):.0%}"
    except (TypeError, ValueError):
        return str(value)


def _canonical(value):
    if isinstance(value, float):
        return fmt_num(value)
    if isinstance(value, (int, str)) or value is None:
        return "" if value is None else str(value).strip()
    return str(value)


def render(template_id: str, **slots) -> Rendered:
    template = TEMPLATES.get(template_id)
    if template is None:
        raise KeyError(f"Không có template '{template_id}'")
    missing = [key for key in template.required if key not in slots]
    if missing:
        raise ValueError(f"Template '{template_id}' thiếu slot: {missing}")
    canonical = {key: _canonical(value) for key, value in slots.items()}
    explanation = template.message.format(**canonical)
    suggestion = template.suggestion.format(**canonical)
    if "{" in explanation or "}" in explanation:
        raise ValueError(f"Template '{template_id}' còn slot chưa render")
    payload = json.dumps(
        {"template": template_id, "version": TEMPLATE_VERSION, "slots": canonical},
        ensure_ascii=False,
        sort_keys=True,
    )
    key = hashlib.sha1(payload.encode("utf-8")).hexdigest()
    return Rendered(
        explanation=explanation,
        suggestion=suggestion,
        message_key=key,
        template_id=template_id,
    )


def render_for_type(type_: str, **slots) -> Rendered:
    template_id = DEFAULT_BY_TYPE.get(type_)
    if template_id is None:
        raise KeyError(f"Không có loại lỗi '{type_}' trong catalog")
    return render(template_id, **slots)


def rule_for(type_: str) -> str:
    template_id = DEFAULT_BY_TYPE.get(type_)
    if template_id is None:
        return "?"
    return TEMPLATES[template_id].rule
