"""Phát hiện lệch xu hướng và lệch chéo nguồn bằng thống kê bền vững."""

from __future__ import annotations

from statistics import median


def theil_sen(points: list[tuple[int, float]]):
    """Hồi quy Theil–Sen: trung vị các độ dốc cặp điểm."""
    if len(points) < 2:
        return None
    slopes = []
    for i in range(len(points)):
        for j in range(i + 1, len(points)):
            dx = points[j][0] - points[i][0]
            if dx:
                slopes.append((points[j][1] - points[i][1]) / dx)
    if not slopes:
        return None
    slope = median(slopes)
    intercept = median(y - slope * x for x, y in points)
    return slope, intercept


def robust_flags(
    points: list[tuple[int, float]],
    min_points: int = 4,
    z: float = 3.5,
    min_abs: float = 10.0,
) -> list[dict]:
    """Trả các điểm lệch khỏi xu hướng; không dùng LLM cho phần số học."""
    points = sorted(points)
    if len(points) < min_points:
        return []
    fit = theil_sen(points)
    if fit is None:
        return []
    slope, intercept = fit
    residuals = [y - (slope * x + intercept) for x, y in points]
    center = median(residuals)
    mad = median(abs(r - center) for r in residuals)
    scale = 1.4826 * mad
    if scale <= 1e-9:
        scale = max(1e-6, sum(abs(r - center) for r in residuals) / len(residuals))
    out = []
    for (period, value), residual in zip(points, residuals):
        if abs(residual) < min_abs:
            continue
        score = abs(residual - center) / scale
        if score < z:
            continue
        out.append({
            "period": int(period),
            "value": value,
            "expected": slope * period + intercept,
            "residual": residual,
            "z": score,
        })
    return out


def cross_source_flags(
    joined,
    factor: float,
    tolerance: float = 0.10,
    skip_geos: set[str] | None = None,
) -> list[dict]:
    """So từng cặp (geo, period) sau quy đổi; chỉ dùng khi hai nguồn cùng đơn vị."""
    skip = skip_geos or set()
    out = []
    for row in joined.itertuples():
        if row.geo_code in skip:
            continue
        expected_a = float(row.value_b) * float(factor)
        if abs(expected_a) < 1e-9:
            continue
        diff = abs(float(row.value_a) - expected_a) / abs(expected_a)
        if diff <= tolerance:
            continue
        out.append({
            "geo_code": row.geo_code,
            "period": int(row.period),
            "value_a": float(row.value_a),
            "value_b": float(row.value_b),
            "expected_a": expected_a,
            "diff": diff,
        })
    return out
