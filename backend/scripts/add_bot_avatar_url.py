#!/usr/bin/env python3
"""
Add avatar_url column to bots table for existing DBs.
Run from backend dir: python scripts/add_bot_avatar_url.py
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


def main():
    if not os.path.isfile(DB_PATH):
        print(f"DB not found at {DB_PATH}. Skipping migration.")
        return
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("PRAGMA table_info(bots)")
    columns = [row[1] for row in cur.fetchall()]
    if "avatar_url" in columns:
        print("Column avatar_url already exists. Skipping.")
    else:
        print("Adding column avatar_url to bots...")
        cur.execute("ALTER TABLE bots ADD COLUMN avatar_url VARCHAR(512)")
    conn.commit()
    conn.close()
    print("Done.")


if __name__ == "__main__":
    main()
