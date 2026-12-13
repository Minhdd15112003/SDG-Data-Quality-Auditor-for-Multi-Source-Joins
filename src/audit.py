"""Nhật ký SQLite chỉ ghi thêm (append-only)."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "data" / "audit.sqlite3"


def _connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(str(path))


def init_db(path: Path | str = DEFAULT_DB) -> None:
    path = Path(path)
    with closing(_connect(path)) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT NOT NULL,
                event_type TEXT NOT NULL,
                payload TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TRIGGER IF NOT EXISTS audit_no_update
            BEFORE UPDATE ON audit_log
            BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END
        """)
        conn.execute("""
            CREATE TRIGGER IF NOT EXISTS audit_no_delete
            BEFORE DELETE ON audit_log
            BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END
        """)
        conn.commit()


def log_event(event_type: str, payload: dict, path: Path | str = DEFAULT_DB) -> None:
    init_db(path)
    with closing(_connect(Path(path))) as conn:
        conn.execute(
            "INSERT INTO audit_log (ts, event_type, payload) VALUES (?, ?, ?)",
            (datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
             event_type, json.dumps(payload, ensure_ascii=False, default=str)),
        )
        conn.commit()


def read_events(path: Path | str = DEFAULT_DB) -> list[dict]:
    init_db(path)
    with closing(_connect(Path(path))) as conn:
        rows = conn.execute("SELECT id, ts, event_type, payload FROM audit_log ORDER BY id").fetchall()
    return [
        {"id": row[0], "ts": row[1], "event_type": row[2], "payload": json.loads(row[3])}
        for row in rows
    ]


def try_mutation(path: Path | str = DEFAULT_DB) -> str:
    """Dùng cho test/đánh giá: chứng minh nhật ký không sửa/xóa được."""
    init_db(path)
    try:
        with closing(_connect(Path(path))) as conn:
            conn.execute("UPDATE audit_log SET event_type = 'x'")
            conn.commit()
        return "sửa được (SAI)"
    except sqlite3.Error as exc:
        return f"bị chặn ({type(exc).__name__})"
