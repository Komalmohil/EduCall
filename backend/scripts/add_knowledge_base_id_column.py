#!/usr/bin/env python3
"""
Add missing columns to knowledge_sources (for existing DBs created with older schema).
Run from backend dir: python scripts/add_knowledge_base_id_column.py
"""

import sqlite3
import os

# Default SQLite path relative to backend
DB_PATH = os.path.join(os.path.dirname(__file__), "..", "aivoice.db")
DB_PATH = os.path.abspath(DB_PATH)

# Columns that may be missing in older knowledge_sources table (name, sql_type)
MIGRATIONS = [
    ("knowledge_base_id", "VARCHAR(36) REFERENCES knowledge_bases(id)"),
    ("crawl_status", "VARCHAR(20) DEFAULT 'idle'"),
    ("crawl_progress", "TEXT DEFAULT '{}'"),  # JSON stored as text
]


def main():
    if not os.path.isfile(DB_PATH):
        print(f"DB not found at {DB_PATH}. Skipping migration.")
        return
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("PRAGMA table_info(knowledge_sources)")
    columns = [row[1] for row in cur.fetchall()]
    for col_name, col_type in MIGRATIONS:
        if col_name in columns:
            print(f"Column {col_name} already exists. Skipping.")
            continue
        print(f"Adding column {col_name} to knowledge_sources...")
        cur.execute(f"ALTER TABLE knowledge_sources ADD COLUMN {col_name} {col_type}")
    conn.commit()
    conn.close()
    print("Done.")


if __name__ == "__main__":
    main()
