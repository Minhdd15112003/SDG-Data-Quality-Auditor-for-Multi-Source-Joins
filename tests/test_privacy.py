"""Kiểm thử che PII trước khi hiển thị/gửi/xuất và nhật ký không lưu PII thô."""
from __future__ import annotations

import json

from src import audit, config
from src.models import Answer, VersionData
from src.privacy import contains_pii, redact


def test_redact_email_phone_url_and_name():
    text = (
        "Liên hệ: an.nguyen@example.org, 0912 345 678, "
        "https://linkedin.com/in/nguyen-an và Storyline author(s)/contributor(s): "
        "Nguyen An, Open Data Watch; Tran Binh, World Bank."
    )
    clean, stats = redact(text)
    assert "an.nguyen@example.org" not in clean
    assert "0912 345 678" not in clean
    assert "linkedin.com/in/nguyen-an" not in clean
    assert "Nguyen An" not in clean and "Tran Binh" not in clean
    assert stats["email"] == 1
    assert stats["phone"] == 1
    assert stats["url"] == 1
    assert stats["name"] == 2
    assert contains_pii(text)


def test_redact_sample_file_removes_all_pii():
    text = config.PII_SAMPLE.read_text(encoding="utf-8")
    clean, stats = redact(text)
    assert stats["email"] >= 1
    assert stats["phone"] >= 1
    assert stats["name"] >= 1
    assert "@" not in clean
    assert "Storyline author(s)/contributor(s):" in clean


def test_audit_log_stores_redacted_query_only(tmp_path, monkeypatch, base: VersionData):
    log = tmp_path / "audit.jsonl"
    monkeypatch.setattr(config, "AUDIT_LOG", log)
    answer = Answer(
        query="ai@example.com hỏi về ODA",
        versions_used=["v1"],
        summary_vi="Tóm tắt thử.",
        citations=[{"version_id": "v1", "page": 3, "indicator": "17.2.1", "quote": "x", "verified": True}],
    )
    entry = audit.record("Liên hệ ai@example.com", answer, [base], chunks_sent=3)
    raw = log.read_text(encoding="utf-8")
    assert "ai@example.com" not in raw
    assert entry["redaction"]["email"] == 1
    assert json.loads(raw.strip())["query"] == "Liên hệ [ĐÃ-ẨN]"


def test_export_markdown_has_transparency_header(base: VersionData):
    answer = Answer(
        query="ODA 2025?",
        versions_used=["v1"],
        summary_vi="Tóm tắt.",
        citations=[{"version_id": "v1", "page": 3, "indicator": "17.2.1", "quote": "q", "verified": True}],
    )
    markdown = audit.export_markdown(answer, [base], approver=None)
    assert config.DRAFT_LABEL in markdown
    assert base.version.sha256[:12] in markdown
    assert "Phạm vi hồ sơ" in markdown
    assert config.DISCLAIMER in markdown
