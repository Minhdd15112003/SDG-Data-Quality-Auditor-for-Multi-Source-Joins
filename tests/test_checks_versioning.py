"""Kiểm thử các phép kiểm tra chất lượng và so sánh hai phiên bản."""
from __future__ import annotations

from src import checks
from src.models import VersionData
from src.versioning import diff_coverage, diff_versions


def test_known_quality_findings(base: VersionData):
    findings, stats, _coverage = checks.run_all_checks([base])
    assert stats["C9"] == 0

    # C3: 31 quốc gia nhưng các nhóm cộng lại 30.
    census = [
        finding for finding in findings if finding.type == "C3" and finding.indicator == "17.19.2"
    ]
    assert census

    # C5: hai mức viện trợ nhân đạo trong cùng trang.
    conflict = [
        finding for finding in findings if finding.type == "C5" and finding.indicator == "17.2.1"
    ]
    assert conflict
    values = {str(item.get("value")) for item in conflict[0].evidence}
    assert {"-35.8", "-31.7"} <= values
    assert {"15.5", "18.7"} <= {part for item in conflict[0].evidence for part in str(item.get("snippet", "")).replace("%", "").split() if part.replace(".", "").isdigit()}

    # C4: trang biểu đồ dạng ảnh chỉ sinh phát hiện thông tin.
    info = [finding for finding in findings if finding.type == "C4" and finding.severity == "info"]
    assert len(info) >= 5

    # C8: chỉ tiêu không có storyline.
    assert any(finding.type == "C8" and finding.severity == "info" for finding in findings)


def test_synthetic_v2_diff_is_detected(base: VersionData, synthetic):
    v2, ground_truth = synthetic
    rows = diff_versions(base.claims, v2.claims)
    assert ground_truth
    assert diff_coverage(rows, ground_truth) == 1.0

    total = [row for row in rows if row["chỉ tiêu"] == "17.3.1" and row["đại lượng"] == "tossd_total"]
    assert total and total[0]["v1"] == "419.6" and total[0]["v2"] == "412.3"

    findings, stats, _coverage = checks.run_all_checks([base, v2])
    assert stats["C9"] > 0
    assert any(finding.type == "C9" for finding in findings)


def test_diff_marks_added_and_removed(base: VersionData, synthetic):
    v2, ground_truth = synthetic
    rows = diff_versions(base.claims, v2.claims)
    statuses = {row["trạng thái"] for row in rows}
    assert "đổi" in statuses
    assert "xóa" in statuses or "mới" in statuses
    assert {truth["kind"] for truth in ground_truth} == {"changed", "removed", "added"}
