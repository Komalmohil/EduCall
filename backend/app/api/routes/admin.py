"""Admin API routes."""

import hashlib
import json
import os
import uuid
from pathlib import Path
from typing import Optional, List
from datetime import datetime, timedelta, date

from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, func, or_, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_db
from app.models.admin_user import AdminUser
from app.models.admin_twilio_credentials import AdminTwilioCredentials
from app.models.admin_google_calendar_credentials import AdminGoogleCalendarCredentials
from app.utils.twilio_credentials import resolve_twilio_credentials
from app.models.lead import Lead, LeadStatus
from app.models.booking import Booking
from app.models.conversation import Conversation, ConversationChannel
from app.models.knowledge import KnowledgeSource, KnowledgeChunk
from app.models.bot import KnowledgeBase
from app.config import settings
from app.api.deps import require_admin_id
from app.integrations.calendar import _resolve_credentials_path

router = APIRouter()

# Directory containing app/ (same convention as app.integrations.calendar)
_ADMIN_BACKEND_ROOT = Path(__file__).resolve().parents[3]
_GOOGLE_CAL_UPLOAD_MAX_BYTES = 512 * 1024


class AdminSignupRequest(BaseModel):
    """Request for admin signup (admins only; agents are created by admin)."""
    name: str
    email: str
    password: str


class DashboardStats(BaseModel):
    """Dashboard statistics."""
    total_leads: int
    leads_today: int
    total_conversations: int
    conversations_today: int
    total_kb_sources: int
    total_kb_chunks: int
    escalation_rate: float
    booking_rate: float


class SystemConfig(BaseModel):
    """System configuration."""
    business_hours_start: int
    business_hours_end: int
    business_hours_timezone: str
    outbound_call_delay_seconds: int
    outbound_max_retries: int
    outbound_retry_interval_minutes: int
    chunk_size: int
    chunk_overlap: int
    retrieval_top_k: int


class PromptTemplate(BaseModel):
    """Prompt template."""
    name: str
    content: str
    description: Optional[str] = None


class QualificationQuestion(BaseModel):
    """Qualification question."""
    id: str
    question: str
    type: str  # text, select, multiselect
    options: Optional[List[str]] = None
    required: bool = True
    order: int


@router.post("/signup")
async def admin_signup(request: AdminSignupRequest, db: AsyncSession = Depends(get_db)):
    """Create a new admin. Only admins can sign up; agents are created by admin from Human Agents."""
    email_normalized = (request.email or "").strip().lower()
    if not email_normalized:
        raise HTTPException(status_code=400, detail="Email is required")
    if not (request.password or "").strip():
        raise HTTPException(status_code=400, detail="Password is required")
    if len(request.password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters")
    existing = await db.execute(select(AdminUser).where(AdminUser.email == email_normalized))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Email already registered")
    password_hash = hashlib.sha256(request.password.encode()).hexdigest()
    admin = AdminUser(
        name=(request.name or "").strip() or "Admin",
        email=email_normalized,
        password_hash=password_hash,
    )
    db.add(admin)
    await db.commit()
    await db.refresh(admin)
    return {"message": "Admin created", "id": str(admin.id), "email": admin.email}


@router.get("/dashboard", response_model=DashboardStats)
async def get_dashboard_stats(
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Get dashboard statistics scoped to current admin."""
    today = datetime.utcnow().date()
    today_start = datetime.combine(today, datetime.min.time())

    # Leads (scoped)
    total_leads = await db.execute(select(func.count(Lead.id)).where(Lead.admin_id == admin_id))
    leads_today = await db.execute(
        select(func.count(Lead.id)).where(Lead.admin_id == admin_id, Lead.created_at >= today_start)
    )

    # Conversations (scoped)
    total_convs = await db.execute(select(func.count(Conversation.id)).where(Conversation.admin_id == admin_id))
    convs_today = await db.execute(
        select(func.count(Conversation.id)).where(Conversation.admin_id == admin_id, Conversation.started_at >= today_start)
    )

    # Knowledge: sources/chunks under this admin's knowledge bases
    kb_subq = select(KnowledgeBase.id).where(KnowledgeBase.admin_id == admin_id)
    total_sources = await db.execute(select(func.count(KnowledgeSource.id)).where(KnowledgeSource.knowledge_base_id.in_(kb_subq)))
    total_chunks = await db.execute(select(func.count(KnowledgeChunk.id)).where(KnowledgeChunk.source_id.in_(select(KnowledgeSource.id).where(KnowledgeSource.knowledge_base_id.in_(kb_subq)))))

    # Rates (scoped)
    escalated = await db.execute(
        select(func.count(Conversation.id)).where(Conversation.admin_id == admin_id, Conversation.escalated == True)
    )
    booked = await db.execute(
        select(func.count(Lead.id)).where(Lead.admin_id == admin_id, Lead.status == LeadStatus.BOOKED)
    )
    
    total_leads_val = total_leads.scalar() or 0
    total_convs_val = total_convs.scalar() or 0
    
    return DashboardStats(
        total_leads=total_leads_val,
        leads_today=leads_today.scalar() or 0,
        total_conversations=total_convs_val,
        conversations_today=convs_today.scalar() or 0,
        total_kb_sources=total_sources.scalar() or 0,
        total_kb_chunks=total_chunks.scalar() or 0,
        escalation_rate=(escalated.scalar() or 0) / max(total_convs_val, 1) * 100,
        booking_rate=(booked.scalar() or 0) / max(total_leads_val, 1) * 100,
    )



def _booking_to_calendar_dict(b: Booking) -> dict:
    """Convert a Booking row to the same shape as Lead.to_dict() for calendar panel."""
    return {
        "id": str(b.id),
        "name": b.name or "",
        "email": b.email or "",
        "phone": b.phone or "",
        "company": None,
        "country": None,
        "source": b.source or "website",
        "status": "booked",
        "score": 0,
        "qualification_answers": {},
        "call_attempts": 0,
        "booking_status": b.status or "confirmed",
        "booking_link": b.booking_link,
        "booked_at": b.created_at.isoformat() if b.created_at else None,
        "booking_slot_start": b.booking_slot_start.isoformat() if b.booking_slot_start else None,
        "notes": None,
        "is_test": "false",
        "is_qualified_lead": None,
        "created_at": b.created_at.isoformat() if b.created_at else "",
        "updated_at": b.updated_at.isoformat() if b.updated_at else None,
        "lead_id": str(b.lead_id) if b.lead_id else None,
    }


@router.get("/bookings")
async def get_bookings(
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
    start: date = Query(..., description="Start date (YYYY-MM-DD)"),
    end: date = Query(..., description="End date (YYYY-MM-DD)"),
):
    """List bookings for calendar view: from bookings table (voice, chat, webhook) and leads with status=booked."""
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    # 1) Rows from bookings table (voice_browser, chat_booking, webhook, etc.) – single source of truth
    # Include admin_id match or admin_id is None (e.g. browser voice without conversation)
    booking_query = (
        select(Booking)
        .where(or_(Booking.admin_id == admin_id, Booking.admin_id.is_(None)))
        .where(Booking.booking_slot_start >= start_dt)
        .where(Booking.booking_slot_start <= end_dt)
        .order_by(Booking.booking_slot_start.asc())
    )
    booking_result = await db.execute(booking_query)
    booking_rows = booking_result.scalars().all()

    # 2) Leads with status=booked in range (for backward compatibility and chat/other flows that update lead)
    lead_query = (
        select(Lead)
        .where(Lead.admin_id == admin_id)
        .where(Lead.status == LeadStatus.BOOKED)
        .where(
            or_(
                and_(
                    Lead.booking_slot_start.isnot(None),
                    Lead.booking_slot_start >= start_dt,
                    Lead.booking_slot_start <= end_dt,
                ),
                and_(
                    Lead.booking_slot_start.is_(None),
                    Lead.booked_at.isnot(None),
                    Lead.booked_at >= start_dt,
                    Lead.booked_at <= end_dt,
                ),
            )
        )
        .order_by(Lead.booking_slot_start.asc().nullslast(), Lead.booked_at.asc())
    )
    lead_result = await db.execute(lead_query)
    leads = lead_result.scalars().all()

    # Merge: prefer booking rows, then add leads not already covered by (slot, email) to avoid duplicates
    seen = set()
    out = []
    for b in booking_rows:
        slot_iso = b.booking_slot_start.isoformat() if b.booking_slot_start else ""
        key = (slot_iso, (b.email or "").strip().lower())
        if key not in seen:
            seen.add(key)
            out.append(_booking_to_calendar_dict(b))
    for lead in leads:
        slot_iso = (lead.booking_slot_start or lead.booked_at).isoformat() if (lead.booking_slot_start or lead.booked_at) else ""
        email = (lead.email or "").strip().lower()
        key = (slot_iso, email)
        if key not in seen:
            seen.add(key)
            out.append(lead.to_dict())

    out.sort(key=lambda x: (x.get("booking_slot_start") or x.get("booked_at") or ""))
    return out


@router.get("/config", response_model=SystemConfig)
async def get_system_config():
    """Get current system configuration (includes business timezone from env or IP detection)."""
    tz = getattr(settings, "business_hours_timezone", None) or "UTC"
    return SystemConfig(
        business_hours_start=settings.business_hours_start,
        business_hours_end=settings.business_hours_end,
        business_hours_timezone=tz,
        outbound_call_delay_seconds=settings.outbound_call_delay_seconds,
        outbound_max_retries=settings.outbound_max_retries,
        outbound_retry_interval_minutes=settings.outbound_retry_interval_minutes,
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
        retrieval_top_k=settings.retrieval_top_k,
    )


def _mask(value: Optional[str], show_last: int = 0) -> Optional[str]:
    """Return masked value for display (e.g. sk-***xyz). Never return raw secrets."""
    if not value or not value.strip():
        return None
    v = value.strip()
    if len(v) <= 4:
        return "***"
    if show_last and len(v) > show_last:
        return v[:3] + "***" + v[-show_last:]
    return v[:4] + "***" if len(v) > 4 else "***"


def _looks_like_masked_placeholder(value: str) -> bool:
    """True if the client sent a masked display value back (do not persist as secret)."""
    return "***" in (value or "")


class TwilioSettingsUpdate(BaseModel):
    """Partial update: only fields present in the JSON body are applied."""

    model_config = ConfigDict(extra="ignore")
    twilio_account_sid: Optional[str] = None
    twilio_auth_token: Optional[str] = None
    twilio_phone_number: Optional[str] = None


class GoogleCalendarIdUpdate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    google_calendar_id: Optional[str] = None


async def _get_or_create_admin_google_calendar(
    db: AsyncSession, admin_id: str
) -> AdminGoogleCalendarCredentials:
    r = await db.execute(
        select(AdminGoogleCalendarCredentials).where(AdminGoogleCalendarCredentials.admin_id == admin_id)
    )
    row = r.scalar_one_or_none()
    if row is None:
        row = AdminGoogleCalendarCredentials(admin_id=admin_id)
        db.add(row)
        await db.flush()
    return row


def _resolved_google_calendar_file_for_admin(admin_id: str, rel_path: str) -> Optional[Path]:
    """Absolute path to the admin's uploaded JSON if it exists and lives under their upload folder."""
    rel = (rel_path or "").strip().replace("\\", "/")
    if not rel:
        return None
    expected = f"uploads/google_calendar/{admin_id}/"
    if not rel.startswith(expected):
        return None
    try:
        p = Path(rel)
        full = p.resolve() if p.is_absolute() else (_ADMIN_BACKEND_ROOT / rel).resolve()
        base = (_ADMIN_BACKEND_ROOT / "uploads" / "google_calendar" / admin_id).resolve()
        full_str = str(full)
        base_str = str(base)
        if not (full_str == base_str or full_str.startswith(base_str + os.sep)):
            return None
        if not full.is_file():
            return None
        return full
    except OSError:
        return None


def _safe_unlink_google_calendar_upload(rel_path: str) -> None:
    """Remove a prior upload under uploads/google_calendar/ only."""
    rel = (rel_path or "").strip()
    if not rel:
        return
    p = Path(rel)
    try:
        full = p.resolve() if p.is_absolute() else (_ADMIN_BACKEND_ROOT / rel).resolve()
        base = (_ADMIN_BACKEND_ROOT / "uploads" / "google_calendar").resolve()
        if not full.is_file():
            return
        full_str = str(full)
        base_str = str(base)
        if not (full_str == base_str or full_str.startswith(base_str + os.sep)):
            return
        full.unlink()
    except OSError:
        pass


@router.get("/settings-keys")
async def get_settings_keys(
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Get current API keys and config for settings UI (masked).

    Values from DB (set via admin console) take precedence over env vars for the live `settings` object.
    Twilio fields show effective credentials (per-admin overrides merged with global/.env).
    Sensitive fields are masked so secrets never leave the server in plain text.
    """
    eff_sid, eff_token, eff_phone = await resolve_twilio_credentials(db, admin_id)

    gc_uploaded = False
    gc_filename = None
    gc_id_db = None
    try:
        gcr = await db.execute(
            select(AdminGoogleCalendarCredentials).where(AdminGoogleCalendarCredentials.admin_id == admin_id)
        )
        gc = gcr.scalar_one_or_none()
        if gc:
            gc_id_db = (gc.google_calendar_id or "").strip() or None
            rel = (gc.credentials_relative_path or "").strip()
            if rel:
                gc_filename = os.path.basename(rel)
                p = Path(rel)
                full = p.resolve() if p.is_absolute() else (_ADMIN_BACKEND_ROOT / rel).resolve()
                try:
                    gc_uploaded = full.is_file()
                except OSError:
                    gc_uploaded = False
    except Exception:
        pass
    env_gc_creds = (getattr(settings, "google_calendar_credentials_file", None) or "").strip() or None
    env_gc_id = (getattr(settings, "google_calendar_id", None) or "").strip() or None
    gc_id_for_form = gc_id_db if gc_id_db is not None else (env_gc_id or "")

    return {
        "openai_api_key": _mask(settings.openai_api_key, 4) if settings.openai_api_key else None,
        "deepgram_api_key": _mask(settings.deepgram_api_key, 4) if settings.deepgram_api_key else None,
        "elevenlabs_api_key": _mask(settings.elevenlabs_api_key, 4) if settings.elevenlabs_api_key else None,
        "groq_api_key": _mask(settings.groq_api_key, 4) if settings.groq_api_key else None,
        "smallest_ai_api_key": _mask(settings.smallest_ai_api_key, 4) if settings.smallest_ai_api_key else None,
        "twilio_account_sid": _mask(eff_sid, 4) if eff_sid else None,
        "twilio_auth_token": _mask(eff_token, 4) if eff_token else None,
        "twilio_phone_number": eff_phone or None,
        "manager_phone_number": settings.manager_phone_number or None,
        "manager_email": settings.manager_email or None,
        "calendly_api_key": _mask(settings.calendly_api_key, 4) if settings.calendly_api_key else None,
        "calendly_event_type_uri": settings.calendly_event_type_uri or None,
        "smtp_host": settings.smtp_host or None,
        "smtp_port": settings.smtp_port,
        "smtp_user": settings.smtp_user or None,
        "smtp_password": _mask(settings.smtp_password, 4) if settings.smtp_password else None,
        "from_email": settings.from_email or None,
        "elevenlabs_voice_id": settings.elevenlabs_voice_id or None,
        "tts_provider": settings.tts_provider or None,
        "smallest_ai_voice_id": settings.smallest_ai_voice_id or None,
        "voice_llm_provider": settings.voice_llm_provider or None,
        "voice_groq_model": settings.voice_groq_model or None,
        "business_hours_start": settings.business_hours_start,
        "business_hours_end": settings.business_hours_end,
        "outbound_call_delay_seconds": settings.outbound_call_delay_seconds,
        "outbound_max_retries": settings.outbound_max_retries,
        "outbound_retry_interval_minutes": settings.outbound_retry_interval_minutes,
        "google_calendar_credentials_uploaded": gc_uploaded,
        "google_calendar_upload_filename": gc_filename,
        "google_calendar_id": gc_id_for_form or None,
        "google_calendar_env_credentials_file": env_gc_creds,
        "google_calendar_env_calendar_id": env_gc_id or None,
    }


class UpdateSettingsRequest(BaseModel):
    """Fields the admin UI can persist to the database.
    Only API keys and operational settings — not provider/model selection
    (those are infrastructure settings controlled via .env)."""
    openai_api_key: Optional[str] = None
    deepgram_api_key: Optional[str] = None
    elevenlabs_api_key: Optional[str] = None
    groq_api_key: Optional[str] = None
    smallest_ai_api_key: Optional[str] = None
    twilio_account_sid: Optional[str] = None
    twilio_auth_token: Optional[str] = None
    twilio_phone_number: Optional[str] = None
    manager_phone_number: Optional[str] = None
    manager_email: Optional[str] = None
    calendly_api_key: Optional[str] = None
    calendly_event_type_uri: Optional[str] = None
    smtp_host: Optional[str] = None
    smtp_port: Optional[int] = None
    smtp_user: Optional[str] = None
    smtp_password: Optional[str] = None
    from_email: Optional[str] = None
    business_hours_start: Optional[int] = None
    business_hours_end: Optional[int] = None
    outbound_call_delay_seconds: Optional[int] = None
    outbound_max_retries: Optional[int] = None
    outbound_retry_interval_minutes: Optional[int] = None


@router.put("/settings-keys")
async def update_settings_keys(
    request: UpdateSettingsRequest,
    admin_id: str = Depends(require_admin_id),
):
    """Save settings to DB and hot-reload them — no server restart required.
    Fields left blank or containing masked placeholders (***) are skipped."""
    from app.core.settings_service import save_settings_to_db
    data = {k: v for k, v in request.model_dump().items() if v is not None}
    await save_settings_to_db(data)
    return {"message": "Settings saved successfully"}


@router.get("/setup-checklist")
async def get_setup_checklist(
    db: AsyncSession = Depends(get_db),
    admin_id: str = Depends(require_admin_id),
):
    """Return which setup steps are complete, based on live settings + DB content."""

    # API keys: minimum viable = OpenAI (for embeddings) or Groq (for voice LLM)
    api_keys_ok = bool(settings.openai_api_key or settings.groq_api_key)

    # Knowledge base: any source uploaded
    kb_ids = select(KnowledgeBase.id).where(KnowledgeBase.admin_id == admin_id)
    kb_count = (
        await db.execute(
            select(func.count(KnowledgeSource.id)).where(
                KnowledgeSource.knowledge_base_id.in_(kb_ids)
            )
        )
    ).scalar() or 0

    # Google Calendar: service account JSON uploaded in Admin → Settings (file present on server)
    google_calendar_ok = False
    try:
        gcr = await db.execute(
            select(AdminGoogleCalendarCredentials).where(AdminGoogleCalendarCredentials.admin_id == admin_id)
        )
        gc = gcr.scalar_one_or_none()
        if gc:
            rel = (gc.credentials_relative_path or "").strip()
            if rel:
                p = Path(rel)
                full = p.resolve() if p.is_absolute() else (_ADMIN_BACKEND_ROOT / rel).resolve()
                try:
                    google_calendar_ok = full.is_file()
                except OSError:
                    google_calendar_ok = False
    except Exception:
        pass

    # Email: host + credentials
    email_ok = bool(settings.smtp_host and settings.smtp_user and settings.smtp_password)

    eff_sid, eff_token, eff_phone = await resolve_twilio_credentials(db, admin_id)
    twilio_ok = bool(eff_sid and eff_token and eff_phone and str(eff_phone).strip())

    return {
        "api_keys": api_keys_ok,
        "knowledge_base": kb_count > 0,
        "twilio": twilio_ok,
        "google_calendar": google_calendar_ok,
        "email": email_ok,
    }


@router.put("/settings/twilio")
async def put_twilio_settings(
    body: TwilioSettingsUpdate,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Save per-admin Twilio overrides. Omitted fields are left unchanged; empty string clears override (use .env for that field)."""
    data = body.model_dump(exclude_unset=True)
    result = await db.execute(
        select(AdminTwilioCredentials).where(AdminTwilioCredentials.admin_id == admin_id)
    )
    row = result.scalar_one_or_none()
    if row is None:
        row = AdminTwilioCredentials(admin_id=admin_id)
        db.add(row)
    if "twilio_account_sid" in data:
        s = (data["twilio_account_sid"] or "").strip()
        row.twilio_account_sid = s or None
    if "twilio_auth_token" in data:
        s = (data["twilio_auth_token"] or "").strip()
        if not s:
            row.twilio_auth_token = None
        elif not _looks_like_masked_placeholder(s):
            row.twilio_auth_token = s
    if "twilio_phone_number" in data:
        s = (data["twilio_phone_number"] or "").strip()
        row.twilio_phone_number = s or None
    await db.commit()
    return {"ok": True}


@router.put("/settings/google-calendar")
async def put_google_calendar_id(
    body: GoogleCalendarIdUpdate,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Set GOOGLE_CALENDAR_ID override for this admin (empty clears; falls back to legacy row / .env)."""
    row = await _get_or_create_admin_google_calendar(db, admin_id)
    data = body.model_dump(exclude_unset=True)
    if "google_calendar_id" in data:
        s = (data["google_calendar_id"] or "").strip()
        row.google_calendar_id = s or None
    await db.commit()
    return {"ok": True}


@router.post("/settings/google-calendar/credentials")
async def upload_google_calendar_credentials(
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
    file: UploadFile = File(...),
):
    """
    Upload a Google service account JSON key for this admin (only when none is stored).
    Stored under uploads/google_calendar/{admin_id}/<uuid>.json. Delete the existing file first to upload again.
    """
    raw = await file.read()
    if len(raw) > _GOOGLE_CAL_UPLOAD_MAX_BYTES:
        raise HTTPException(status_code=400, detail="File too large (max 512 KB).")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise HTTPException(status_code=400, detail="Invalid JSON file.")
    if data.get("type") != "service_account" or not data.get("client_email"):
        raise HTTPException(
            status_code=400,
            detail="File must be a Google service account JSON key (type service_account, with client_email).",
        )

    row = await _get_or_create_admin_google_calendar(db, admin_id)
    old_rel = (row.credentials_relative_path or "").strip()
    if old_rel:
        resolved = _resolve_credentials_path(old_rel)
        if resolved and os.path.isfile(resolved):
            raise HTTPException(
                status_code=409,
                detail="A credentials file is already stored. Delete it first, then upload a new file.",
            )
        row.credentials_relative_path = None
        await db.flush()

    upload_dir = _ADMIN_BACKEND_ROOT / "uploads" / "google_calendar" / admin_id
    upload_dir.mkdir(parents=True, exist_ok=True)
    fname = f"service-account-{uuid.uuid4().hex}.json"
    dest = upload_dir / fname
    dest.write_bytes(raw)
    rel_path = f"uploads/google_calendar/{admin_id}/{fname}"

    row.credentials_relative_path = rel_path
    await db.commit()
    return {"ok": True, "filename": fname, "relative_path": rel_path}


@router.get("/settings/google-calendar/credentials")
async def download_google_calendar_credentials(
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Download the uploaded service account JSON for this admin (same session as Settings)."""
    r = await db.execute(
        select(AdminGoogleCalendarCredentials).where(AdminGoogleCalendarCredentials.admin_id == admin_id)
    )
    row = r.scalar_one_or_none()
    rel = (row.credentials_relative_path or "").strip() if row else ""
    path = _resolved_google_calendar_file_for_admin(admin_id, rel) if rel else None
    if path is None:
        raise HTTPException(status_code=404, detail="No uploaded credentials file for this admin.")
    return FileResponse(
        path=str(path),
        media_type="application/json",
        filename=path.name,
        content_disposition_type="inline",
    )


@router.delete("/settings/google-calendar/credentials")
async def delete_google_calendar_credentials(
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Remove uploaded JSON from disk and clear the stored path; booking falls back to .env / legacy."""
    r = await db.execute(
        select(AdminGoogleCalendarCredentials).where(AdminGoogleCalendarCredentials.admin_id == admin_id)
    )
    row = r.scalar_one_or_none()
    if row:
        rel = (row.credentials_relative_path or "").strip()
        if rel:
            _safe_unlink_google_calendar_upload(rel)
        row.credentials_relative_path = None
        await db.commit()
    return {"ok": True}


@router.get("/prompts")
async def list_prompts():
    """List all prompt templates."""
    # In production, these would be stored in the database
    return {
        "prompts": [
            {
                "name": "system_prompt",
                "description": "Main system prompt for the AI agent",
                "content": get_default_system_prompt(),
            },
            {
                "name": "greeting",
                "description": "Initial greeting message",
                "content": "Hello! I'm an AI assistant from [Company]. How can I help you today?",
            },
            {
                "name": "qualification_intro",
                "description": "Intro before qualification questions",
                "content": "I'd like to learn more about your project so I can better assist you. May I ask a few questions?",
            },
            {
                "name": "booking_prompt",
                "description": "Prompt for scheduling a meeting",
                "content": "Based on our conversation, I think it would be great to schedule a call with our team. Would you like me to show you some available times?",
            },
            {
                "name": "escalation_prompt",
                "description": "Message when escalating to human",
                "content": "I understand you'd like to speak with a team member. Let me connect you with our senior manager right away.",
            },
        ]
    }


@router.get("/qualification-flow")
async def get_qualification_flow():
    """Get the qualification question flow."""
    # In production, this would be stored in the database
    return {
        "questions": [
            QualificationQuestion(
                id="project_type",
                question="What type of project are you looking to build?",
                type="select",
                options=["Web Application", "Mobile App", "API/Backend", "Data/AI Solution", "Other"],
                required=True,
                order=1,
            ),
            QualificationQuestion(
                id="timeline",
                question="What's your expected timeline for this project?",
                type="select",
                options=["Immediately", "1-3 months", "3-6 months", "6+ months", "Not sure"],
                required=True,
                order=2,
            ),
            QualificationQuestion(
                id="budget_range",
                question="Do you have a budget range in mind?",
                type="select",
                options=["Under $10k", "$10k-$50k", "$50k-$100k", "$100k+", "Not determined"],
                required=True,
                order=3,
            ),
            QualificationQuestion(
                id="decision_maker",
                question="Are you the decision maker for this project?",
                type="select",
                options=["Yes", "No, but I can influence", "I'm gathering information"],
                required=True,
                order=4,
            ),
            QualificationQuestion(
                id="description",
                question="Could you briefly describe your project requirements?",
                type="text",
                required=False,
                order=5,
            ),
        ]
    }


@router.get("/voice-options")
async def get_voice_options():
    """Get available voice options for TTS."""
    return {
        "voices": [
            {"id": "21m00Tcm4TlvDq8ikWAM", "name": "Rachel", "provider": "elevenlabs"},
            {"id": "AZnzlk1XvdvUeBnXmlld", "name": "Domi", "provider": "elevenlabs"},
            {"id": "EXAVITQu4vr4xnSDxMaL", "name": "Bella", "provider": "elevenlabs"},
            {"id": "MF3mGyEYCl7XYWbV9V6O", "name": "Elli", "provider": "elevenlabs"},
            {"id": "alloy", "name": "Alloy", "provider": "openai"},
            {"id": "echo", "name": "Echo", "provider": "openai"},
            {"id": "fable", "name": "Fable", "provider": "openai"},
            {"id": "onyx", "name": "Onyx", "provider": "openai"},
            {"id": "nova", "name": "Nova", "provider": "openai"},
            {"id": "shimmer", "name": "Shimmer", "provider": "openai"},
        ],
        "current": settings.elevenlabs_voice_id,
    }


@router.get("/analytics")
async def get_analytics(
    days: int = 30,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Get analytics data for the specified period, scoped to current admin."""
    start_date = datetime.utcnow() - timedelta(days=days)

    # Leads over time (scoped)
    leads_query = select(
        func.date_trunc('day', Lead.created_at).label('date'),
        func.count(Lead.id).label('count')
    ).where(
        Lead.admin_id == admin_id,
        Lead.created_at >= start_date
    ).group_by(
        func.date_trunc('day', Lead.created_at)
    ).order_by('date')

    leads_result = await db.execute(leads_query)
    leads_by_day = [{"date": str(r.date.date()), "count": r.count} for r in leads_result.all()]

    # Conversations by channel (scoped)
    channel_query = select(
        Conversation.channel,
        func.count(Conversation.id).label('count')
    ).where(
        Conversation.admin_id == admin_id,
        Conversation.started_at >= start_date
    ).group_by(Conversation.channel)

    channel_result = await db.execute(channel_query)
    by_channel = {str(r.channel.value): r.count for r in channel_result.all() if r.channel}

    # Conversion funnel (scoped)
    funnel = {}
    for status in LeadStatus:
        result = await db.execute(
            select(func.count(Lead.id)).where(
                Lead.admin_id == admin_id,
                Lead.status == status,
                Lead.created_at >= start_date
            )
        )
        funnel[status.value] = result.scalar() or 0
    
    return {
        "period_days": days,
        "leads_by_day": leads_by_day,
        "conversations_by_channel": by_channel,
        "lead_funnel": funnel,
    }


def get_default_system_prompt() -> str:
    """Get the default system prompt."""
    return """You are a helpful AI assistant for a software consulting company. Your role is to:

1. Answer questions about our services, expertise, and delivery models
2. Qualify potential leads by understanding their project needs
3. Schedule consultations when appropriate
4. Escalate to human team members when needed

Guidelines:
- Be professional, friendly, and helpful
- Use the knowledge base to provide accurate information
- Ask clarifying questions when needed
- If you don't know something, say so honestly
- When a lead seems qualified, offer to schedule a meeting
- If a user specifically asks for a human or you can't help, offer to escalate

Company Information:
- We specialize in custom software development
- Our expertise includes web apps, mobile apps, APIs, and AI solutions
- We work with startups and enterprises
- Typical project timelines are 2-6 months
- We offer fixed-price and time-and-materials engagement models

Remember: You are speaking on behalf of the company. Be helpful but don't make commitments you can't keep."""
