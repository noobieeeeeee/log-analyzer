import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
DB_PATH = DATA_DIR / "logs.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS uploads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    filename TEXT NOT NULL,
    uploaded_at TEXT NOT NULL DEFAULT (datetime('now')),
    line_count INTEGER NOT NULL,
    format TEXT
);
CREATE TABLE IF NOT EXISTS entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    upload_id INTEGER NOT NULL REFERENCES uploads(id) ON DELETE CASCADE,
    line_no INTEGER NOT NULL,
    ts TEXT,
    level TEXT,
    message TEXT,
    raw TEXT NOT NULL,
    source TEXT,
    event_id TEXT,
    task_category TEXT
);
CREATE INDEX IF NOT EXISTS idx_entries_upload ON entries(upload_id);
CREATE INDEX IF NOT EXISTS idx_entries_level ON entries(upload_id, level);
CREATE INDEX IF NOT EXISTS idx_entries_ts ON entries(upload_id, ts);
"""


def init_db() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with connect() as c:
        c.executescript(SCHEMA)
        existing = {row["name"] for row in c.execute("PRAGMA table_info(entries)")}
        for col in ("source", "event_id", "task_category"):
            if col not in existing:
                c.execute(f"ALTER TABLE entries ADD COLUMN {col} TEXT")


@contextmanager
def connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()
