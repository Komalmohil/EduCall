"""Mongo-backed admin signup, portal login, and dashboard (matches Next.js admin API)."""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, List

from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase
from pydantic import BaseModel

from app.api.deps import require_admin_id
from app.config import settings
from app.db.database import get_db

admin_router = APIRouter()
agent_router = APIRouter()


class AdminSignupRequest(BaseModel):
    name: str
    email: str
    password: str


class AgentLoginRequest(BaseModel):
    email: str
    password: str


class DashboardStats(BaseModel):
    """Same fields as legacy SQL /api/admin/dashboard for the admin home page."""

    total_leads: int
    leads_today: int
    total_conversations: int
    conversations_today: int
    total_kb_sources: int
    total_kb_chunks: int
    escalation_rate: float
    booking_rate: float


def _hash_pw(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()


@admin_router.post("/signup")
async def admin_signup(request: AdminSignupRequest, db: AsyncIOMotorDatabase = Depends(get_db)):
    """Register a new admin in MongoDB (admin_users)."""
    email_normalized = (request.email or "").strip().lower()
    if not email_normalized:
        raise HTTPException(status_code=400, detail="Email is required")
    if not (request.password or "").strip():
        raise HTTPException(status_code=400, detail="Password is required")
    if len(request.password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters")

    existing = await db["admin_users"].find_one({"email": email_normalized}, projection={"_id": 1})
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")

    now = datetime.utcnow()
    new_id = str(uuid.uuid4())
    doc = {
        "id": new_id,
        "name": (request.name or "").strip() or "Admin",
        "email": email_normalized,
        "password_hash": _hash_pw(request.password),
        "created_at": now,
        "updated_at": now,
    }
    await db["admin_users"].insert_one(doc)
    return {"message": "Admin created", "id": new_id, "email": email_normalized}


def _backend_root() -> Path:
    return Path(__file__).resolve().parents[3]


def _google_calendar_file_ok() -> bool:
    fn = (getattr(settings, "google_calendar_credentials_file", None) or "").strip()
    if not fn:
        return False
    p = Path(fn)
    if not p.is_absolute():
        p = _backend_root() / fn
    try:
        return p.is_file()
    except OSError:
        return False


@admin_router.get("/dashboard", response_model=DashboardStats)
async def get_dashboard_stats(
    admin_id: str = Depends(require_admin_id),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """Aggregate counts from MongoDB (scoped by admin_id where the schema supports it)."""
    today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)

    lead_q: dict[str, Any] = {"admin_id": admin_id}
    total_leads = await db["leads"].count_documents(lead_q)
    leads_today = await db["leads"].count_documents(
        {**lead_q, "created_at": {"$gte": today_start}}
    )

    conv_q: dict[str, Any] = {"admin_id": admin_id}
    total_conversations = await db["conversations"].count_documents(conv_q)
    conversations_today = await db["conversations"].count_documents(
        {
            **conv_q,
            "$or": [
                {"started_at": {"$gte": today_start}},
                {"created_at": {"$gte": today_start}},
            ],
        }
    )

    # URL KB (global to deployment) + optional file chunks per knowledge base
    n_url_pages = await db["url_kb_pages"].count_documents({})
    kb_ids: List[Any] = await db["knowledge_chunks"].distinct("knowledge_base_id")
    n_kb_bases = len([x for x in kb_ids if x is not None and x != ""])
    total_kb_sources = int(n_url_pages + n_kb_bases)
    total_kb_chunks = int(
        await db["url_kb_chunks"].count_documents({})
        + await db["knowledge_chunks"].count_documents({})
    )

    escalated_n = await db["conversations"].count_documents({**conv_q, "escalated": True})
    booked_n = await db["leads"].count_documents({**lead_q, "status": "booked"})

    esc_rate = (escalated_n / total_conversations * 100.0) if total_conversations else 0.0
    book_rate = (booked_n / total_leads * 100.0) if total_leads else 0.0

    return DashboardStats(
        total_leads=int(total_leads),
        leads_today=int(leads_today),
        total_conversations=int(total_conversations),
        conversations_today=int(conversations_today),
        total_kb_sources=total_kb_sources,
        total_kb_chunks=total_kb_chunks,
        escalation_rate=round(esc_rate, 2),
        booking_rate=round(book_rate, 2),
    )


@admin_router.get("/setup-checklist")
async def get_setup_checklist(
    _admin_id: str = Depends(require_admin_id),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """Lightweight setup flags for the admin dashboard checklist (env + Mongo content)."""
    api_keys_ok = bool(getattr(settings, "openai_api_key", None) or getattr(settings, "groq_api_key", None))

    kb_any = (
        await db["url_kb_pages"].count_documents({}) > 0
        or await db["knowledge_chunks"].count_documents({}) > 0
    )

    twilio_ok = bool(
        (getattr(settings, "twilio_account_sid", None) or "").strip()
        and (getattr(settings, "twilio_auth_token", None) or "").strip()
        and (getattr(settings, "twilio_phone_number", None) or "").strip()
    )

    email_ok = bool(
        (getattr(settings, "smtp_host", None) or "").strip()
        and (getattr(settings, "smtp_user", None) or "").strip()
        and (getattr(settings, "smtp_password", None) or "").strip()
    )

    return {
        "api_keys": api_keys_ok,
        "knowledge_base": kb_any,
        "twilio": twilio_ok,
        "google_calendar": _google_calendar_file_ok(),
        "email": email_ok,
    }


@agent_router.post("/login")
async def agent_login(request: AgentLoginRequest, db: AsyncIOMotorDatabase = Depends(get_db)):
    """
    Unified login: try admin_users first, then human_agents.
    Response shape matches legacy SQL route for the Next.js admin/counselor UI.
    """
    email_normalized = (request.email or "").strip().lower()
    if not email_normalized or not (request.password or "").strip():
        raise HTTPException(status_code=401, detail="Invalid credentials")

    password_hash = _hash_pw(request.password)

    admin = await db["admin_users"].find_one({"email": email_normalized})
    if admin and admin.get("password_hash") == password_hash:
        return {
            "role": "admin",
            "admin_id": admin.get("id") or str(admin.get("_id", "")),
            "name": admin.get("name", "Admin"),
            "email": admin.get("email", email_normalized),
        }

    agent = await db["human_agents"].find_one({"email": email_normalized})
    if not agent:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    if agent.get("is_active") is False:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    if not agent.get("password_hash"):
        raise HTTPException(
            status_code=401,
            detail="Account has no password set. Reset it from Admin.",
        )
    if agent["password_hash"] != password_hash:
        raise HTTPException(status_code=401, detail="Invalid credentials")

    now = datetime.utcnow()
    aid = agent.get("id") or str(agent.get("_id", ""))
    await db["human_agents"].update_one(
        {"email": email_normalized},
        {"$set": {"last_active_at": now, "updated_at": now}},
    )

    return {
        "agent_id": aid,
        "admin_id": agent.get("admin_id"),
        "name": agent.get("name", ""),
        "email": agent.get("email", email_normalized),
        "role": agent.get("role") or "agent",
    }
