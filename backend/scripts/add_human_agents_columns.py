#!/usr/bin/env python3
"""
Add missing columns to human_agents table for existing DBs (role, is_available,
current_status, total_conversations, avg_response_time_seconds, avg_quality_score,
total_ratings, sla_breaches, last_active_at).
Run from backend dir: python scripts/add_human_agents_columns.py

Uses DATABASE_URL from environment/.env if set, otherwise defaults to backend/aivoice.db.
"""

import os
import sqlite3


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

MIGRATIONS = [
    ("role", "VARCHAR(20) DEFAULT 'agent'"),
    ("is_available", "INTEGER DEFAULT 0"),
    ("current_status", "VARCHAR(50) DEFAULT 'offline'"),
    ("total_conversations", "INTEGER DEFAULT 0"),
    ("avg_response_time_seconds", "INTEGER"),
    ("avg_quality_score", "REAL"),
    ("total_ratings", "INTEGER DEFAULT 0"),
    ("sla_breaches", "INTEGER DEFAULT 0"),
    ("last_active_at", "TEXT"),
]


def main():
    if not os.path.isfile(DB_PATH):
        print(f"DB not found at {DB_PATH}. Skipping migration.")
        return
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("PRAGMA table_info(human_agents)")
    columns = [row[1] for row in cur.fetchall()]
    for col_name, col_type in MIGRATIONS:
        if col_name in columns:
            print(f"Column {col_name} already exists. Skipping.")
            continue
        print(f"Adding column {col_name} to human_agents...")
        cur.execute(f"ALTER TABLE human_agents ADD COLUMN {col_name} {col_type}")
    conn.commit()
    conn.close()
    print("Done.")


if __name__ == "__main__":
    main()
