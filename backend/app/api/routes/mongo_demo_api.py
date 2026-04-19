"""
Mongo-backed read API for admin UI when SQL routers are not mounted.
Populated by: python scripts/seed_demo_data.py
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.api.deps import require_admin_id
from app.config import settings
from app.db.database import get_db

bots_router = APIRouter()
knowledge_router = APIRouter()
calls_router = APIRouter()
logs_router = APIRouter()
agents_router = APIRouter()
admin_extras_router = APIRouter()
fine_tuning_router = APIRouter()


def _iso(dt: Any) -> Optional[str]:
    if dt is None:
        return None
    if isinstance(dt, datetime):
        return dt.isoformat()
    return str(dt)


async def _bot_name(db: AsyncIOMotorDatabase, bot_id: Optional[str]) -> Optional[str]:
    if not bot_id:
        return None
    b = await db["bots"].find_one({"id": bot_id}, projection={"name": 1})
    return (b or {}).get("name")


@bots_router.get("")
async def list_bots(admin_id: str = Depends(require_admin_id), db: AsyncIOMotorDatabase = Depends(get_db)):
    cur = db["bots"].find({"admin_id": admin_id}).sort("created_at", -1)
    items = []
    async for doc in cur:
        items.append(
            {
                "id": doc["id"],
                "name": doc.get("name", ""),
                "description": doc.get("description"),
                "nickname": doc.get("nickname"),
                "organization_name": doc.get("organization_name"),
                "avatar_url": doc.get("avatar_url"),
                "personality": doc.get("personality"),
                "model": doc.get("model"),
                "temperature": doc.get("temperature", 0.7),
                "language": doc.get("language", "auto"),
                "fallback_action": doc.get("fallback_action"),
                "fallback_contact": doc.get("fallback_contact"),
                "escalation_enabled": doc.get("escalation_enabled", True),
                "escalation_phone_number": doc.get("escalation_phone_number"),
                "escalation_mode": doc.get("escalation_mode"),
                "auto_escalate_on_failure": doc.get("auto_escalate_on_failure", False),
                "escalation_timeout_seconds": doc.get("escalation_timeout_seconds", 300),
                "is_active": doc.get("is_active", True),
                "is_default_for_calls": doc.get("is_default_for_calls", False),
                "last_trained_at": doc.get("last_trained_at"),
                "created_at": _iso(doc.get("created_at")),
                "updated_at": _iso(doc.get("updated_at")),
                "knowledge_bases": doc.get("knowledge_bases") or [],
            }
        )
    return {"items": items}


@knowledge_router.get("/bases")
async def list_knowledge_bases(admin_id: str = Depends(require_admin_id), db: AsyncIOMotorDatabase = Depends(get_db)):
    cur = db["knowledge_bases"].find({"admin_id": admin_id}).sort("created_at", -1)
    items = []
    async for doc in cur:
        items.append(
            {
                "id": doc["id"],
                "name": doc.get("name", ""),
                "description": doc.get("description"),
                "source_count": int(doc.get("source_count") or 0),
                "total_chunks": int(doc.get("total_chunks") or 0),
                "created_at": _iso(doc.get("created_at")),
                "updated_at": _iso(doc.get("updated_at")),
            }
        )
    return {"items": items}


@calls_router.get("")
async def list_calls(
    limit: int = 50,
    offset: int = 0,
    escalated: Optional[bool] = None,
    admin_id: str = Depends(require_admin_id),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    q: Dict[str, Any] = {"admin_id": admin_id, "channel": {"$in": ["voice_web", "outbound", "voice_phone"]}}
    if escalated is not None:
        q["escalated"] = escalated
    cur = db["conversations"].find(q).sort("started_at", -1).skip(offset).limit(limit)
    out = []
    async for c in cur:
        out.append(
            {
                "id": c["id"],
                "session_id": c.get("session_id", ""),
                "channel": c.get("channel"),
                "lead_id": c.get("lead_id"),
                "state": c.get("state", "completed"),
                "call_sid": c.get("call_sid"),
                "call_duration": c.get("call_duration"),
                "escalated": bool(c.get("escalated")),
                "started_at": _iso(c.get("started_at")),
                "ended_at": _iso(c.get("ended_at")),
            }
        )
    return out


@calls_router.get("/stats/overview")
async def call_stats_overview(admin_id: str = Depends(require_admin_id), db: AsyncIOMotorDatabase = Depends(get_db)):
    q = {"admin_id": admin_id}
    total = await db["conversations"].count_documents({**q, "channel": {"$in": ["voice_web", "outbound", "voice_phone", "chat"]}})
    pipeline = [{"$match": q}, {"$group": {"_id": "$channel", "n": {"$sum": 1}}}]
    by_channel: Dict[str, int] = {}
    async for row in db["conversations"].aggregate(pipeline):
        ch = row.get("_id") or "unknown"
        by_channel[str(ch)] = int(row.get("n") or 0)
    esc = await db["conversations"].count_documents({**q, "escalated": True})
    return {
        "total_calls": total,
        "by_channel": {
            "chat": by_channel.get("chat", 0),
            "voice_web": by_channel.get("voice_web", 0),
            "outbound": by_channel.get("outbound", 0),
            "voice_phone": by_channel.get("voice_phone", 0),
        },
        "escalation_rate": round((esc / total * 100.0) if total else 0.0, 2),
        "avg_duration_seconds": 180,
    }


@logs_router.get("/recordings")
async def list_recordings(
    limit: int = Query(50, le=200),
    skip: int = 0,
    lead_id: Optional[str] = None,
    admin_id: str = Depends(require_admin_id),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    q: Dict[str, Any] = {"admin_id": admin_id}
    conv_ids: Optional[List[str]] = None
    if lead_id and str(lead_id).strip():
        lid = str(lead_id).strip()
        conv_ids = [d["id"] async for d in db["conversations"].find({"lead_id": lid, "admin_id": admin_id}, projection={"id": 1})]
        if not conv_ids:
            return {"items": [], "total": 0}
        q["conversation_id"] = {"$in": conv_ids}

    total = await db["call_recordings"].count_documents(q)
    cur = db["call_recordings"].find(q).sort("created_at", -1).skip(skip).limit(limit)
    items = []
    async for rec in cur:
        conv = await db["conversations"].find_one({"id": rec["conversation_id"]})
        items.append(
            {
                "id": rec["id"],
                "conversation_id": rec["conversation_id"],
                "twilio_recording_sid": rec.get("twilio_recording_sid"),
                "recording_url": rec.get("recording_url"),
                "duration_seconds": rec.get("duration_seconds"),
                "transcript": rec.get("transcript"),
                "transcription_status": rec.get("transcription_status", "completed"),
                "created_at": _iso(rec.get("created_at")) or "",
                "transcribed_at": _iso(rec.get("transcribed_at")),
                "conversation": {
                    "id": (conv or {}).get("id", rec["conversation_id"]),
                    "session_id": (conv or {}).get("session_id", ""),
                    "channel": (conv or {}).get("channel"),
                    "started_at": _iso((conv or {}).get("started_at")) or "",
                    "ended_at": _iso((conv or {}).get("ended_at")),
                },
            }
        )
    return {"items": items, "total": total}


@logs_router.get("/stats")
async def logs_stats(admin_id: str = Depends(require_admin_id), db: AsyncIOMotorDatabase = Depends(get_db)):
    q = {"admin_id": admin_id}
    total = await db["conversations"].count_documents(q)
    chat = await db["conversations"].count_documents({**q, "channel": "chat"})
    vw = await db["conversations"].count_documents({**q, "channel": "voice_web"})
    vp = await db["conversations"].count_documents({**q, "channel": "voice_phone"})
    ob = await db["conversations"].count_documents({**q, "channel": "outbound"})
    return {
        "total_conversations": total,
        "chat_conversations": chat,
        "voice_web_conversations": vw,
        "voice_phone_conversations": vp + ob,
    }


@logs_router.get("/conversations")
async def list_log_conversations(
    limit: int = 100,
    channel: Optional[str] = None,
    bot_id: Optional[str] = None,
    search: Optional[str] = None,
    admin_id: str = Depends(require_admin_id),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    q: Dict[str, Any] = {"admin_id": admin_id}
    if channel:
        q["channel"] = channel
    if bot_id and bot_id != "all":
        q["bot_id"] = bot_id
    cur = db["conversations"].find(q).sort("started_at", -1).limit(limit)
    items = []
    async for c in cur:
        cid = c["id"]
        msg_count = await db["messages"].count_documents({"conversation_id": cid})
        has_rec = await db["call_recordings"].count_documents({"conversation_id": cid}) > 0
        bn = await _bot_name(db, c.get("bot_id"))
        items.append(
            {
                "id": cid,
                "session_id": c.get("session_id", ""),
                "channel": c.get("channel", "chat"),
                "bot_id": c.get("bot_id"),
                "bot_name": bn,
                "lead_id": c.get("lead_id"),
                "state": c.get("state", "completed"),
                "page_url": c.get("page_url"),
                "call_sid": c.get("call_sid"),
                "call_duration": c.get("call_duration"),
                "escalated": bool(c.get("escalated")),
                "started_at": _iso(c.get("started_at")) or "",
                "ended_at": _iso(c.get("ended_at")),
                "message_count": msg_count,
                "has_recording": has_rec,
            }
        )
    if search and search.strip():
        s = search.strip().lower()
        items = [x for x in items if s in (x.get("session_id") or "").lower() or s in (x.get("id") or "").lower()]
    return {"items": items, "total": len(items)}


@logs_router.get("/conversations/{conversation_id}")
async def get_log_conversation(
    conversation_id: str,
    admin_id: str = Depends(require_admin_id),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    c = await db["conversations"].find_one({"id": conversation_id, "admin_id": admin_id})
    if not c:
        raise HTTPException(status_code=404, detail="Conversation not found")
    cur = db["messages"].find({"conversation_id": conversation_id}).sort("created_at", 1)
    messages = []
    async for m in cur:
        messages.append(
            {
                "id": m["id"],
                "role": m.get("role", "user"),
                "content": m.get("content", ""),
                "sources": m.get("sources"),
                "created_at": _iso(m.get("created_at")) or "",
            }
        )
    return {"messages": messages, "conversation": {"id": c["id"], "session_id": c.get("session_id")}}


@agents_router.get("")
async def list_agents(admin_id: str = Depends(require_admin_id), db: AsyncIOMotorDatabase = Depends(get_db)):
    cur = db["human_agents"].find({"admin_id": admin_id}).sort("name", 1)
    items = []
    async for a in cur:
        bot_ids = a.get("bot_ids") or []
        bots_mini = []
        for bid in bot_ids:
            b = await db["bots"].find_one({"id": bid}, projection={"name": 1, "id": 1})
            if b:
                bots_mini.append({"id": b["id"], "name": b.get("name", "")})
        active_conv = await db["conversations"].count_documents(
            {"admin_id": admin_id, "assigned_agent_id": a["id"], "state": {"$ne": "ended"}}
        )
        items.append(
            {
                "id": a["id"],
                "name": a.get("name", ""),
                "email": a.get("email", ""),
                "phone_number": a.get("phone_number"),
                "is_active": a.get("is_active", True),
                "is_available": a.get("is_available", False),
                "total_conversations": int(a.get("total_conversations") or 0),
                "active_conversations_count": active_conv,
                "created_at": _iso(a.get("created_at")) or "",
                "bots": bots_mini,
            }
        )
    return {"items": items}


@agents_router.get("/by-bot/{bot_id}")
async def agents_by_bot(bot_id: str, admin_id: str = Depends(require_admin_id), db: AsyncIOMotorDatabase = Depends(get_db)):
    cur = db["human_agents"].find({"admin_id": admin_id, "bot_ids": bot_id})
    agents = []
    async for a in cur:
        agents.append({"id": a["id"], "name": a.get("name", ""), "email": a.get("email", "")})
    return {"agents": agents, "primary_agent_id": agents[0]["id"] if agents else None}


@admin_extras_router.get("/config")
async def admin_config():
    return {
        "business_hours_start": getattr(settings, "business_hours_start", 9),
        "business_hours_end": getattr(settings, "business_hours_end", 18),
        "business_hours_timezone": getattr(settings, "business_hours_timezone", None) or "UTC",
        "outbound_call_delay_seconds": getattr(settings, "outbound_call_delay_seconds", 5),
        "chunk_size": getattr(settings, "chunk_size", 800),
        "chunk_overlap": getattr(settings, "chunk_overlap", 100),
        "retrieval_top_k": getattr(settings, "retrieval_top_k", 5),
    }


@admin_extras_router.get("/bookings")
async def admin_bookings(
    start: Optional[str] = None,
    end: Optional[str] = None,
    admin_id: str = Depends(require_admin_id),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """Return leads with status=booked in JSON shape similar to Lead list."""
    cur = db["leads"].find({"admin_id": admin_id, "status": "booked"}).sort("created_at", -1).limit(50)
    items = []
    async for doc in cur:
        items.append(
            {
                "id": doc["id"],
                "name": doc.get("name"),
                "email": doc.get("email"),
                "phone": doc.get("phone"),
                "status": doc.get("status"),
                "created_at": _iso(doc.get("created_at")),
                "booking_link": doc.get("booking_link"),
                "booking_status": doc.get("booking_status"),
            }
        )
    return items


@fine_tuning_router.get("/stats/summary")
async def fine_tuning_stats_summary(admin_id: str = Depends(require_admin_id)):
    """Stub so Admin → Fine-tuning page can load without SQL backend."""
    return {"total": 0, "pending": 0, "approved": 0, "rejected": 0, "applied": 0, "admin_id": admin_id}


@admin_extras_router.get("/lead-qualifying-criteria")
async def list_criteria(admin_id: str = Depends(require_admin_id), db: AsyncIOMotorDatabase = Depends(get_db)):
    cur = db["lead_qualifying_criteria"].find({"admin_id": admin_id}).sort("sort_order", 1)
    items = []
    async for doc in cur:
        items.append(
            {
                "id": doc["id"],
                "key": doc.get("key", ""),
                "label": doc.get("label", ""),
                "field_type": doc.get("field_type", "text"),
                "options": doc.get("options"),
                "required": bool(doc.get("required", False)),
                "sort_order": int(doc.get("sort_order") or 0),
                "active": bool(doc.get("active", True)),
                "rule_type": doc.get("rule_type"),
                "lead_field": doc.get("lead_field"),
                "created_at": _iso(doc.get("created_at")),
                "updated_at": _iso(doc.get("updated_at")),
            }
        )
    return items
