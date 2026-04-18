#!/usr/bin/env python3
"""
Rename "India Team Assistant" bot to "YTII Bot" and unlink any KB other than "Your Team in India"
so the bot only uses its respective knowledge base.
Run from backend dir. Requires backend at http://localhost:8000
"""

import json
import urllib.request
import urllib.error
import sys

API_BASE = "http://localhost:8000/api"


def req(method: str, path: str, body: dict | None = None) -> dict:
    url = f"{API_BASE}{path}"
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"} if data else {},
    )
    with urllib.request.urlopen(request, timeout=30) as r:
        return json.loads(r.read().decode())


def main():
    # 1. Find bot named "India Team Assistant"
    data = req("GET", "/bots")
    items = data.get("items") or []
    bot = None
    for b in items:
        if (b.get("name") or "").strip() == "India Team Assistant":
            bot = b
            break
    if not bot:
        print('No bot named "India Team Assistant" found.', file=sys.stderr)
        sys.exit(1)

    bot_id = bot["id"]
    print(f'Found bot: "{bot["name"]}" (id={bot_id})')

    # 2. Rename to "YTII Bot"
    req("PUT", f"/bots/{bot_id}", {"name": "YTII Bot"})
    print('Renamed to "YTII Bot".')

    # 3. Get full bot with knowledge_bases
    bot_detail = req("GET", f"/bots/{bot_id}")
    kbs = bot_detail.get("knowledge_bases") or []

    # 4. Unlink any KB that is not "Your Team in India"
    ytii_name = "Your Team in India"
    for kb in kbs:
        kb_name = (kb.get("name") or "").strip()
        if kb_name != ytii_name:
            kb_id = kb.get("id")
            if kb_id:
                req("DELETE", f"/bots/{bot_id}/knowledge-bases/{kb_id}")
                print(f'Unlinked KB "{kb_name}" from bot.')
    print("Done. Bot now uses only the \"Your Team in India\" knowledge base.")


if __name__ == "__main__":
    try:
        main()
    except urllib.error.HTTPError as e:
        body = e.read().decode() if e.fp else ""
        print(f"Error: {e.code} {body[:300]}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
