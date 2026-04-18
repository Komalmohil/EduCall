#!/usr/bin/env python3
"""
Add missing escalation (and related) columns to bots table for existing DBs.
Run from backend dir: python scripts/add_bots_escalation_columns.py

Uses DATABASE_URL from environment/.env if set (e.g. sqlite:///./aivoice.db),
otherwise defaults to backend/aivoice.db.
"""

import os
import sqlite3

# Prefer same DB as the app (from .env / config)
def _get_db_path():
    try:
        from app.config import settings
        url = (os.environ.get("DATABASE_URL") or getattr(settings, "database_url", None) or "")
        if url.startswith("sqlite:///"):
            path = url.replace("sqlite:///", "").strip("/")
            if path.startswith("./"):
                path = path[2:]
            if path and not path.startswith("file:"):
                if not os.path.isabs(path):
                    backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
                    path = os.path.join(backend_dir, path)
                return os.path.abspath(path)
    except Exception:
        pass
    backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.abspath(os.path.join(backend_dir, "aivoice.db"))

DB_PATH = _get_db_path()

# Columns that may be missing in older bots table (name, sql_type for SQLite)
MIGRATIONS = [
    ("escalation_enabled", "INTEGER DEFAULT 1"),
    ("escalation_phone_number", "VARCHAR(50)"),
    ("escalation_mode", "VARCHAR(50) DEFAULT 'first_available'"),
    ("auto_escalate_on_failure", "INTEGER DEFAULT 0"),
    ("escalation_timeout_seconds", "INTEGER DEFAULT 300"),
]


def main():
    if not os.path.isfile(DB_PATH):
        print(f"DB not found at {DB_PATH}. Skipping migration.")
        return
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("PRAGMA table_info(bots)")
    columns = [row[1] for row in cur.fetchall()]
    for col_name, col_type in MIGRATIONS:
        if col_name in columns:
            print(f"Column {col_name} already exists. Skipping.")
            continue
        print(f"Adding column {col_name} to bots...")
        cur.execute(f"ALTER TABLE bots ADD COLUMN {col_name} {col_type}")
    conn.commit()
    conn.close()
    print("Done.")


if __name__ == "__main__":
    main()
