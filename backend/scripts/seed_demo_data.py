#!/usr/bin/env python3
"""Load demo students, bots, knowledge bases, counselors, chats, and recordings into MongoDB.

Usage (from backend/):
  python scripts/seed_demo_data.py
  python scripts/seed_demo_data.py --force   # clear demo-tagged docs and re-seed

Requires the same env as the app (MONGODB_URI optional; uses in-memory mock if unset).
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
from pathlib import Path

# Resolve backend/ on sys.path
_BACKEND = Path(__file__).resolve().parents[1]
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

# Load .env like app.main (so MONGODB_URI is available when seeding)
try:
    from dotenv import load_dotenv

    load_dotenv(_BACKEND / ".env")
    load_dotenv(_BACKEND.parent / ".env")
except Exception:
    pass

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def _run(force: bool) -> None:
    from app.db.database import init_db, get_mongo_db
    from app.db.seed_demo import run_seed_demo_data

    if not (os.environ.get("MONGODB_URI") or "").strip():
        logger.warning(
            "MONGODB_URI is not set: the app uses an in-memory Mongo per process. "
            "This seed only affects this Python process. For data to show in the admin UI, "
            "set MONGODB_URI to a real MongoDB (same as the API), then run this script again."
        )

    await init_db()
    db = get_mongo_db()
    summary = await run_seed_demo_data(db, force=force)
    logger.info("Done: %s", summary)


def main() -> None:
    p = argparse.ArgumentParser(description="Seed MongoDB with EduCall demo data.")
    p.add_argument("--force", action="store_true", help="Remove previous demo seed and insert again.")
    args = p.parse_args()
    asyncio.run(_run(args.force))


if __name__ == "__main__":
    main()
