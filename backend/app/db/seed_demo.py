"""Insert demo documents into MongoDB for local development (students, bots, KB, counselors, chats, recordings)."""

from __future__ import annotations

import hashlib
import logging
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, List

logger = logging.getLogger(__name__)

ADMIN_ID = "admin-default"
DEMO_TAG = "demo_seed_v1"


def _pw(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()


async def run_seed_demo_data(db: Any, *, force: bool = False) -> Dict[str, Any]:
    """
    Idempotent-ish: if collections already contain demo-tagged docs and not force, skip heavy insert.
    Pass force=True to re-seed (clears demo-tagged rows first).
    """
    summary: Dict[str, Any] = {"admin_id": ADMIN_ID, "inserted": {}, "skipped": False}

    marker = await db["seed_meta"].find_one({"tag": DEMO_TAG})
    if marker and not force:
        summary["skipped"] = True
        summary["message"] = "Demo data already present. Run with force=True to re-seed."
        return summary

    if force:
        await _clear_demo(db)

    now = datetime.utcnow()
    kb_ids = [str(uuid.uuid4()) for _ in range(3)]
    bot_ids = [str(uuid.uuid4()) for _ in range(2)]
    agent_ids = [str(uuid.uuid4()) for _ in range(2)]
    lead_ids = [str(uuid.uuid4()) for _ in range(8)]
    conv_ids = [str(uuid.uuid4()) for _ in range(5)]
    rec_ids = [str(uuid.uuid4()) for _ in range(3)]

    # --- Knowledge bases ---
    kbs: List[Dict[str, Any]] = [
        {
            "id": kb_ids[0],
            "admin_id": ADMIN_ID,
            "name": "Admissions 2026 — Programs & Fees",
            "description": "Official program list, tuition, and intake dates.",
            "source_count": 2,
            "total_chunks": 12,
            "created_at": now - timedelta(days=14),
            "updated_at": now,
            "_demo": DEMO_TAG,
        },
        {
            "id": kb_ids[1],
            "admin_id": ADMIN_ID,
            "name": "Campus Life & Housing",
            "description": "Dorms, dining, and student services.",
            "source_count": 1,
            "total_chunks": 8,
            "created_at": now - timedelta(days=10),
            "updated_at": now,
            "_demo": DEMO_TAG,
        },
        {
            "id": kb_ids[2],
            "admin_id": ADMIN_ID,
            "name": "International Students",
            "description": "Visa, IELTS, and application checklist.",
            "source_count": 1,
            "total_chunks": 15,
            "created_at": now - timedelta(days=7),
            "updated_at": now,
            "_demo": DEMO_TAG,
        },
    ]
    await db["knowledge_bases"].insert_many(kbs)
    summary["inserted"]["knowledge_bases"] = len(kbs)

    # --- Knowledge chunks (text only; no embeddings required for UI counts) ---
    chunk_docs: List[Dict[str, Any]] = []
    for i, kb in enumerate(kb_ids[:2]):
        for j in range(4):
            chunk_docs.append(
                {
                    "id": str(uuid.uuid4()),
                    "knowledge_base_id": kb,
                    "content": f"Demo chunk {j+1} for KB {i+1}. Programs include Engineering, Business, and Design. Contact admissions@example.edu.",
                    "chunk_index": j,
                    "created_at": now - timedelta(days=i),
                    "_demo": DEMO_TAG,
                }
            )
    if chunk_docs:
        await db["knowledge_chunks"].insert_many(chunk_docs)
    summary["inserted"]["knowledge_chunks"] = len(chunk_docs)

    # --- Bots ---
    bots: List[Dict[str, Any]] = [
        {
            "id": bot_ids[0],
            "admin_id": ADMIN_ID,
            "name": "EduCall Admissions Assistant",
            "description": "Answers admissions questions and qualifies prospective students.",
            "nickname": "Ava",
            "organization_name": "Demo University",
            "avatar_url": None,
            "personality": "customer_support",
            "model": "gpt-4o-mini",
            "temperature": 0.65,
            "language": "auto",
            "fallback_action": "contact_support",
            "fallback_contact": "admissions@example.edu",
            "escalation_enabled": True,
            "escalation_phone_number": None,
            "escalation_mode": "first_available",
            "auto_escalate_on_failure": False,
            "escalation_timeout_seconds": 300,
            "is_active": True,
            "is_default_for_calls": True,
            "last_trained_at": None,
            "created_at": now - timedelta(days=20),
            "updated_at": now,
            "knowledge_base_ids": [kb_ids[0], kb_ids[2]],
            "knowledge_bases": [
                {"id": kb_ids[0], "name": kbs[0]["name"], "description": kbs[0]["description"], "source_count": 2, "total_chunks": 12},
                {"id": kb_ids[2], "name": kbs[2]["name"], "description": kbs[2]["description"], "source_count": 1, "total_chunks": 15},
            ],
            "_demo": DEMO_TAG,
        },
        {
            "id": bot_ids[1],
            "admin_id": ADMIN_ID,
            "name": "Campus Visit & Events",
            "description": "Helps with open house dates and campus tours.",
            "nickname": "Campus Guide",
            "organization_name": "Demo University",
            "avatar_url": None,
            "personality": "marketing",
            "model": "gpt-4o-mini",
            "temperature": 0.8,
            "language": "auto",
            "fallback_action": "best_guess",
            "fallback_contact": None,
            "escalation_enabled": True,
            "escalation_phone_number": None,
            "escalation_mode": "round_robin",
            "auto_escalate_on_failure": False,
            "escalation_timeout_seconds": 180,
            "is_active": True,
            "is_default_for_calls": False,
            "last_trained_at": None,
            "created_at": now - timedelta(days=5),
            "updated_at": now,
            "knowledge_base_ids": [kb_ids[1]],
            "knowledge_bases": [
                {"id": kb_ids[1], "name": kbs[1]["name"], "description": kbs[1]["description"], "source_count": 1, "total_chunks": 8},
            ],
            "_demo": DEMO_TAG,
        },
    ]
    await db["bots"].insert_many(bots)
    summary["inserted"]["bots"] = len(bots)

    # --- Human counselors ---
    agents: List[Dict[str, Any]] = [
        {
            "id": agent_ids[0],
            "admin_id": ADMIN_ID,
            "name": "Priya Sharma",
            "email": "counselor1@educall.demo",
            "phone_number": "+919876543210",
            "password_hash": _pw("Counselor@123"),
            "role": "agent",
            "is_active": True,
            "is_available": True,
            "current_status": "available",
            "total_conversations": 42,
            "bot_ids": [bot_ids[0]],
            "created_at": now - timedelta(days=60),
            "updated_at": now,
            "last_active_at": now - timedelta(hours=1),
            "_demo": DEMO_TAG,
        },
        {
            "id": agent_ids[1],
            "admin_id": ADMIN_ID,
            "name": "James Wilson",
            "email": "counselor2@educall.demo",
            "phone_number": "+14155550100",
            "password_hash": _pw("Counselor@123"),
            "role": "supervisor",
            "is_active": True,
            "is_available": False,
            "current_status": "offline",
            "total_conversations": 128,
            "bot_ids": [bot_ids[0], bot_ids[1]],
            "created_at": now - timedelta(days=120),
            "updated_at": now,
            "last_active_at": now - timedelta(days=1),
            "_demo": DEMO_TAG,
        },
    ]
    await db["human_agents"].insert_many(agents)
    summary["inserted"]["human_agents"] = len(agents)

    # --- Leads (students) ---
    statuses = ["new", "contacted", "qualified", "booked", "new", "contacted", "lost", "new"]
    names = [
        ("Ananya Patel", "ananya.p@email.com", "+919811122233"),
        ("Marcus Lee", "marcus.lee@email.com", "+16505550123"),
        ("Sofia Rossi", "sofia.r@email.com", "+393331112233"),
        ("David Kim", "david.kim@email.com", "+821055501234"),
        ("Emma Müller", "emma.m@email.com", "+491701234567"),
        ("Ryan O'Neil", "ryan.oneil@email.com", "+353851234567"),
        ("Li Wei", "li.wei@email.com", "+8613800138000"),
        ("Hannah Brooks", "hannah.b@email.com", "+447700900123"),
    ]
    leads: List[Dict[str, Any]] = []
    for i, lid in enumerate(lead_ids):
        nm, em, ph = names[i]
        leads.append(
            {
                "id": lid,
                "admin_id": ADMIN_ID,
                "name": nm,
                "email": em,
                "phone": ph,
                "company": "Springfield High" if i % 2 == 0 else None,
                "country": ["IN", "US", "IT", "KR", "DE", "IE", "CN", "GB"][i],
                "source": "website",
                "status": statuses[i],
                "score": 20 + i * 5,
                "call_attempts": 1 if i % 3 == 0 else 0,
                "is_test": "false",
                "qualification_answers": {
                    "program_interest": "Computer Science",
                    "intake": "Fall 2026",
                    "education_level": "12th" if i < 4 else "Bachelor's",
                    "application_stage": "just exploring" if i % 2 else "ready to apply",
                },
                "notes": "Interested in scholarship options." if i == 0 else None,
                "is_qualified_lead": "Yes" if statuses[i] == "qualified" else ("No" if statuses[i] == "lost" else None),
                "created_at": now - timedelta(days=i * 2, hours=i),
                "updated_at": now,
                "_demo": DEMO_TAG,
            }
        )
    await db["leads"].insert_many(leads)
    summary["inserted"]["leads"] = len(leads)

    # --- Conversations & messages ---
    channels = ["chat", "chat", "voice_web", "outbound", "voice_web"]
    for i, cid in enumerate(conv_ids):
        lead_id = lead_ids[i % len(lead_ids)]
        started = now - timedelta(days=i + 1, hours=2)
        conv = {
            "id": cid,
            "session_id": f"demo-sess-{cid[:8]}",
            "admin_id": ADMIN_ID,
            "bot_id": bot_ids[0] if i % 2 == 0 else bot_ids[1],
            "lead_id": lead_id,
            "channel": channels[i],
            "state": "completed",
            "escalated": i == 2,
            "call_sid": f"CA_demo_{i}" if "voice" in channels[i] or channels[i] == "outbound" else None,
            "call_duration": 120 + i * 30 if channels[i] != "chat" else None,
            "started_at": started,
            "ended_at": started + timedelta(minutes=8 + i),
            "created_at": started,
            "page_url": "https://demo-university.edu/admissions",
            "transcript": None,
            "summary": None,
            "_demo": DEMO_TAG,
        }
        await db["conversations"].insert_one(conv)

        msgs = [
            {"id": str(uuid.uuid4()), "conversation_id": cid, "role": "user", "content": "Hi, what are the deadlines for Fall 2026?", "created_at": started},
            {
                "id": str(uuid.uuid4()),
                "conversation_id": cid,
                "role": "assistant",
                "content": "Fall 2026 undergraduate deadline is May 1 for international applicants. Would you like the checklist?",
                "created_at": started + timedelta(seconds=12),
            },
        ]
        if channels[i] == "chat":
            msgs.append(
                {
                    "id": str(uuid.uuid4()),
                    "conversation_id": cid,
                    "role": "user",
                    "content": "Yes, please email it to me.",
                    "created_at": started + timedelta(seconds=40),
                }
            )
        for m in msgs:
            m["_demo"] = DEMO_TAG
            await db["messages"].insert_one(m)

    summary["inserted"]["conversations"] = len(conv_ids)
    summary["inserted"]["messages"] = await db["messages"].count_documents({"_demo": DEMO_TAG})

    # --- Call recordings (voice conversations only) ---
    voice_conv_indices = [2, 3, 4]
    for j, idx in enumerate(voice_conv_indices):
        cid = conv_ids[idx]
        rid = rec_ids[j]
        await db["call_recordings"].insert_one(
            {
                "id": rid,
                "conversation_id": cid,
                "admin_id": ADMIN_ID,
                "twilio_recording_sid": f"RE_demo_{j}",
                "recording_url": None,
                "duration_seconds": 145 + j * 20,
                "transcript": "Agent: Thank you for calling Demo University. Student: I have a question about IELTS requirements. Agent: We require 6.5 overall for undergrad...",
                "transcription_status": "completed",
                "created_at": now - timedelta(days=j + 1),
                "transcribed_at": now - timedelta(days=j + 1),
                "_demo": DEMO_TAG,
            }
        )
    summary["inserted"]["call_recordings"] = len(voice_conv_indices)

    # --- Lead qualifying criteria (admin UI) ---
    criteria = [
        {
            "id": str(uuid.uuid4()),
            "admin_id": ADMIN_ID,
            "key": "program_interest",
            "label": "Program of interest",
            "field_type": "select",
            "options": ["Engineering", "Business", "Design", "Undecided"],
            "required": True,
            "sort_order": 1,
            "active": True,
            "rule_type": None,
            "lead_field": None,
            "created_at": now,
            "updated_at": now,
            "_demo": DEMO_TAG,
        },
        {
            "id": str(uuid.uuid4()),
            "admin_id": ADMIN_ID,
            "key": "intake",
            "label": "Preferred intake",
            "field_type": "select",
            "options": ["Fall 2026", "Spring 2027", "Fall 2027"],
            "required": True,
            "sort_order": 2,
            "active": True,
            "rule_type": None,
            "lead_field": None,
            "created_at": now,
            "updated_at": now,
            "_demo": DEMO_TAG,
        },
        {
            "id": str(uuid.uuid4()),
            "admin_id": ADMIN_ID,
            "key": "gpa_or_percentage",
            "label": "GPA or percentage",
            "field_type": "text",
            "options": None,
            "required": False,
            "sort_order": 3,
            "active": True,
            "rule_type": None,
            "lead_field": "gpa_or_percentage",
            "created_at": now,
            "updated_at": now,
            "_demo": DEMO_TAG,
        },
    ]
    await db["lead_qualifying_criteria"].insert_many(criteria)
    summary["inserted"]["lead_qualifying_criteria"] = len(criteria)

    # --- URL KB sample page (optional keyword search demos) ---
    await db["url_kb_pages"].update_one(
        {"url": "https://demo-university.edu/admissions/faq"},
        {
            "$set": {
                "url": "https://demo-university.edu/admissions/faq",
                "title": "Admissions FAQ",
                "text": "Application fee is $50. Early decision deadline is November 1. Regular decision is January 15.",
                "source": "demo",
                "updated_at": now,
                "_demo": DEMO_TAG,
            }
        },
        upsert=True,
    )
    await db["url_kb_chunks"].insert_one(
        {
            "source": "demo",
            "url": "https://demo-university.edu/admissions/faq",
            "chunk_index": 0,
            "content": "Application fee is $50. Early decision deadline is November 1. Regular decision is January 15.",
            "created_at": now,
            "_demo": DEMO_TAG,
        }
    )

    await db["seed_meta"].update_one(
        {"tag": DEMO_TAG},
        {"$set": {"tag": DEMO_TAG, "seeded_at": now, "summary": summary}},
        upsert=True,
    )

    summary["message"] = (
        "Demo data inserted. Login: admin@example.com / Admin@123 or counselor1@educall.demo / Counselor@123"
    )
    logger.info("Seed demo complete: %s", summary["inserted"])
    return summary


async def _clear_demo(db: Any) -> None:
    q = {"_demo": DEMO_TAG}
    for coll in [
        "knowledge_chunks",
        "knowledge_bases",
        "bots",
        "human_agents",
        "leads",
        "messages",
        "conversations",
        "call_recordings",
        "lead_qualifying_criteria",
        "url_kb_chunks",
    ]:
        try:
            await db[coll].delete_many(q)
        except Exception as e:
            logger.debug("clear %s: %s", coll, e)
    await db["url_kb_pages"].delete_many({"_demo": DEMO_TAG})
    await db["seed_meta"].delete_one({"tag": DEMO_TAG})
