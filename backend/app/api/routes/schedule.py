"""Scheduling API routes (Calendly integration and direct calendar booking)."""

import logging
from datetime import datetime, date
from typing import Optional, List, Tuple

from uuid import UUID


# When year is not provided while booking (e.g. "25 February", "25-02"), use this year.
DEFAULT_BOOKING_YEAR = 2026


def _normalize_date_parts(s: str) -> str:
    """Pad single-digit day/month so 11-3-2026 -> 11-03-2026, 3-11-2026 -> 03-11-2026."""
    import re
    s = s.strip()
    # Match parts separated by - or /: allow 1-2 digits each, then 4-digit year
    parts = re.split(r"[-/]", s)
    if len(parts) != 3:
        return s
    out = []
    for i, p in enumerate(parts):
        p = p.strip()
        if len(p) == 1:
            p = "0" + p
        out.append(p)
    sep = "-" if "-" in s else "/"
    return sep.join(out)


def _parse_date(s: str) -> Optional[date]:
    """Parse date from YYYY-MM-DD, DD-MM-YYYY, MM-DD-YYYY, or day/month without year (default year 2026). Returns date or None."""
    s = (s or "").strip()
    if not s:
        return None
    # 1) Try full formats first (with year)
    normalized = _normalize_date_parts(s)
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%m-%d-%Y", "%d/%m/%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(normalized, fmt).date()
        except (ValueError, TypeError):
            continue
    # 2) Two parts only (e.g. "25-02", "25/02"): treat as DD-MM and use default year
    import re
    parts = re.split(r"[-/\s]+", s.strip())
    parts = [p.strip() for p in parts if p.strip()]
    if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
        d1, d2 = int(parts[0]), int(parts[1])
        for day_first in (True, False):
            day = d1 if day_first else d2
            month = d2 if day_first else d1
            if 1 <= month <= 12 and 1 <= day <= 31:
                try:
                    return date(DEFAULT_BOOKING_YEAR, month, day)
                except ValueError:
                    continue
    # 3) Month name (e.g. "25 February", "February 25", "25th February"): use default year if missing
    import re as _re
    s_ordinal = _re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", s, flags=_re.IGNORECASE)  # 25th -> 25
    s_ordinal = _re.sub(r"\s+", " ", s_ordinal.replace(",", " ")).strip()  # normalize spaces
    has_year = bool(_re.search(r"\b20\d{2}\b", s_ordinal))
    combined = s_ordinal.strip() if has_year else (s_ordinal.strip() + f" {DEFAULT_BOOKING_YEAR}")
    for fmt in ("%d %B %Y", "%d %b %Y", "%B %d %Y", "%b %d %Y"):
        try:
            return datetime.strptime(combined, fmt).date()
        except (ValueError, TypeError):
            continue
    return None


def is_weekend(date_ymd: str) -> bool:
    """Return True if date is Saturday or Sunday. Accepts YYYY-MM-DD, DD-MM-YYYY, MM-DD-YYYY."""
    d = _parse_date(date_ymd)
    if d is None:
        return False  # Unparseable: don't treat as weekend
    return d.weekday() >= 5  # 5=Saturday, 6=Sunday


def is_within_working_hours(date_ymd: str, time_hm: str, start_hour: int, end_hour: int, tz_name: str) -> Tuple[bool, Optional[str]]:
    """
    Check if time_hm (HH:MM in business timezone) falls within [start_hour, end_hour) (24h).
    Returns (True, None) if within hours, else (False, error_message).
    """
    parts = (time_hm or "").strip().split(":", 1)
    try:
        hour = int(parts[0] or 0)
        minute = int(parts[1]) if len(parts) > 1 and (parts[1] or "").strip() else 0
    except (ValueError, TypeError):
        return False, "Invalid time format. Use HH:MM (e.g. 10:00 or 14:30)."
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return False, "Invalid time. Use e.g. 10:00 or 2:30 PM."
    # Treat time as being in the given timezone (booking times are in business/local time)
    slot_minutes = hour * 60 + minute
    start_minutes = start_hour * 60
    end_minutes = end_hour * 60  # exclusive: 19 means up to 18:59
    if slot_minutes < start_minutes:
        return False, f"We're only available between {start_hour:02d}:00 and {end_hour:02d}:00. Please choose a time within working hours."
    if slot_minutes >= end_minutes:
        return False, f"We're only available between {start_hour:02d}:00 and {end_hour:02d}:00. Please choose a time within working hours."
    return True, None


from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from zoneinfo import ZoneInfo

from app.db.database import get_db, AsyncSessionLocal
from app.models.lead import Lead, LeadStatus
from app.models.conversation import Conversation
from app.models.booking import Booking
from app.config import settings


def _slot_start_utc(date_ymd: str, time_hm: str, timezone: str) -> Optional[datetime]:
    """Parse date (YYYY-MM-DD) and time (HH:MM) in the given timezone; return naive UTC datetime."""
    try:
        tz = ZoneInfo(timezone)
        time_hm = (time_hm or "").strip()
        if ":" not in time_hm and time_hm.isdigit():
            time_hm = f"{int(time_hm):02d}:00"
        elif ":" in time_hm:
            h, _, m = time_hm.partition(":")
            time_hm = f"{int(h or 0):02d}:{int(m or 0):02d}"
        local_dt = datetime.strptime(f"{date_ymd} {time_hm}", "%Y-%m-%d %H:%M").replace(tzinfo=tz)
        return local_dt.astimezone(ZoneInfo("UTC")).replace(tzinfo=None)
    except Exception:
        return None


def _normalize_time_hm(time_hm: str) -> str:
    """Normalize time to HH:MM for comparison."""
    time_hm = (time_hm or "").strip()
    if ":" not in time_hm and time_hm.isdigit():
        return f"{int(time_hm):02d}:00"
    if ":" in time_hm:
        h, _, m = time_hm.partition(":")
        return f"{int(h or 0):02d}:{int(m or 0):02d}"
    return "00:00"


async def is_slot_already_booked(
    db: AsyncSession,
    date_ymd: str,
    time_hm: str,
    business_tz: str,
    admin_id: Optional[str] = None,
    exclude_lead_id: Optional[str] = None,
) -> bool:
    """
    Return True if the given (date, time) in business timezone is already booked.
    Uses the bookings table as single source of truth (confirmed bookings only).
    exclude_lead_id: when rescheduling, exclude bookings for this lead.
    """
    target_date = date_ymd.strip()
    target_time = _normalize_time_hm(time_hm)
    query = select(Booking).where(Booking.status == "confirmed")
    if exclude_lead_id:
        query = query.where((Booking.lead_id.is_(None)) | (Booking.lead_id != exclude_lead_id))
    if admin_id:
        query = query.where(Booking.admin_id == admin_id)
    result = await db.execute(query)
    bookings = result.scalars().all()
    tz = ZoneInfo(business_tz)
    utc_tz = ZoneInfo("UTC")
    for b in bookings:
        slot_utc = b.booking_slot_start
        if not slot_utc:
            continue
        slot_utc_aware = slot_utc.replace(tzinfo=utc_tz) if slot_utc.tzinfo is None else slot_utc
        local_dt = slot_utc_aware.astimezone(tz)
        existing_date = local_dt.strftime("%Y-%m-%d")
        existing_time = local_dt.strftime("%H:%M")
        if existing_date == target_date and existing_time == target_time:
            return True
    return False


async def get_suggested_slots(
    db: AsyncSession,
    date_ymd: str,
    time_hm: str,
    business_tz: str,
    max_suggestions: int = 4,
    admin_id: Optional[str] = None,
) -> List[Tuple[str, str]]:
    """
    Return up to max_suggestions (date_ymd, time_hm) slots that are not already booked.
    Suggests same day +30min, +1h, next weekday same time, etc.
    """
    from datetime import timedelta

    start_h = getattr(settings, "business_hours_start", 9)
    end_h = getattr(settings, "business_hours_end", 19)
    tz = ZoneInfo(business_tz)
    parsed = _parse_date(date_ymd)
    if not parsed:
        return []
    time_hm = _normalize_time_hm(time_hm)
    parts = time_hm.split(":", 1)
    try:
        hour = int(parts[0] or 0)
        minute = int(parts[1]) if len(parts) > 1 else 0
    except (ValueError, TypeError):
        return []
    base_minutes = hour * 60 + minute
    suggestions = []
    # Same day: +30 min, +1h, +1h30, +2h
    for delta_min in [30, 60, 90, 120]:
        m = base_minutes + delta_min
        if m >= end_h * 60:
            break
        h, mi = m // 60, m % 60
        cand_time = f"{h:02d}:{mi:02d}"
        within, _ = is_within_working_hours(date_ymd, cand_time, start_h, end_h, business_tz)
        if not within:
            continue
        already = await is_slot_already_booked(db, date_ymd, cand_time, business_tz, admin_id=admin_id)
        if not already:
            suggestions.append((date_ymd, cand_time))
            if len(suggestions) >= max_suggestions:
                return suggestions
    # Next weekdays, same time
    for day_delta in range(1, 8):
        next_d = parsed + timedelta(days=day_delta)
        if next_d.weekday() >= 5:
            continue
        next_ymd = next_d.strftime("%Y-%m-%d")
        already = await is_slot_already_booked(db, next_ymd, time_hm, business_tz, admin_id=admin_id)
        if not already:
            suggestions.append((next_ymd, time_hm))
            if len(suggestions) >= max_suggestions:
                return suggestions
    return suggestions


async def create_booking_record(
    db: AsyncSession,
    *,
    name: str,
    email: str,
    booking_slot_start_utc: datetime,
    source: str,
    lead_id: Optional[str] = None,
    admin_id: Optional[str] = None,
    phone: Optional[str] = None,
    booking_link: Optional[str] = None,
    duration_minutes: int = 60,
) -> Optional[Booking]:
    """
    Insert a row into the bookings table. Call this after every successful calendar/voice booking.
    source: chat_booking | voice_browser | voice_phone | webhook | schedule_api
    """
    try:
        scheduled_date_val = booking_slot_start_utc.date() if hasattr(booking_slot_start_utc, "date") else None
        scheduled_time_val = booking_slot_start_utc.time() if hasattr(booking_slot_start_utc, "time") else None
        booking = Booking(
            lead_id=lead_id,
            admin_id=admin_id,
            name=name,
            email=email,
            phone=phone,
            booking_slot_start=booking_slot_start_utc,
            scheduled_date=scheduled_date_val,
            scheduled_time=scheduled_time_val,
            duration_minutes=duration_minutes,
            source=source,
            status="confirmed",
            booking_link=booking_link,
        )
        db.add(booking)
        await db.flush()
        return booking
    except Exception as e:
        logger.exception("create_booking_record failed: %s", e)
        try:
            await db.rollback()
        except Exception:
            pass
        return None


router = APIRouter()
logger = logging.getLogger(__name__)


# ---- Direct calendar booking (replaces n8n webhook) ----

class VoiceBookingPayload(BaseModel):
    """Payload for voice-call booking: creates calendar event and returns booking_link."""
    name: str
    email: str
    date: str  # YYYY-MM-DD
    time: str  # HH:MM (24h)
    timezone: Optional[str] = None  # Optional; calendar uses GOOGLE_CALENDAR_TIMEZONE (e.g. Asia/Kolkata) for the event


async def create_booking_via_calendar(
    payload: dict, admin_id: Optional[str] = None
) -> Tuple[bool, str, Optional[str]]:
    """
    Create a calendar event directly using Google Calendar (ISO time).
    Payload must have: name, email, date (YYYY-MM-DD or DD-MM-YYYY), time (HH:MM).
    Returns (success, message, booking_link). booking_link is the calendar event URL.
    Does NOT check for double-booking; use create_booking_via_calendar_checked for that.
    """
    required = {"name", "email", "date", "time"}
    if not all(payload.get(k) for k in required):
        return False, "Missing required fields: name, email, date, time", None
    raw_date = payload.get("date", "").strip()
    parsed = _parse_date(raw_date)
    if not parsed:
        return False, "Invalid date format. Please use a date like 2026-03-11 or 11-03-2026.", None
    date_ymd = parsed.strftime("%Y-%m-%d")
    payload["date"] = date_ymd
    if is_weekend(date_ymd):
        return False, "We're closed on weekends. Please choose a weekday (Monday to Friday).", None
    time_hm = (payload.get("time") or "").strip()
    start_h = getattr(settings, "business_hours_start", 9)
    end_h = getattr(settings, "business_hours_end", 19)
    tz_name = getattr(settings, "business_hours_timezone", None) or "UTC"
    within, err = is_within_working_hours(date_ymd, time_hm, start_h, end_h, tz_name)
    if not within:
        return False, err or "Please choose a time within working hours.", None
    from app.integrations.calendar import create_calendar_event, resolve_google_calendar_for_booking

    creds_path, _ = await resolve_google_calendar_for_booking(admin_id)
    if not creds_path or not str(creds_path).strip():
        return False, (
            "Google Calendar not configured. Upload a service account JSON in Admin → Settings "
            "or set GOOGLE_CALENDAR_CREDENTIALS_FILE in .env."
        ), None
    # Use calendar timezone (default Asia/Kolkata) so events are always marked in Indian time
    calendar_tz = getattr(settings, "google_calendar_timezone", None) or "Asia/Kolkata"
    success, message, booking_link = await create_calendar_event(
        name=payload["name"],
        email=payload["email"],
        date_ymd=payload["date"],
        time_hm=payload["time"],
        timezone=calendar_tz,
        duration_minutes=60,
        admin_id=admin_id,
    )
    return success, message, booking_link


async def create_booking_via_calendar_checked(
    db: AsyncSession,
    payload: dict,
    admin_id: Optional[str] = None,
    exclude_lead_id: Optional[str] = None,
) -> Tuple[bool, str, Optional[str]]:
    """
    Check that the slot is not already booked, then create the calendar event.
    Use this for all booking entry points (webhook, chat, voice).
    """
    required = {"name", "email", "date", "time"}
    if not all(payload.get(k) for k in required):
        return False, "Missing required fields: name, email, date, time", None
    raw_date = payload.get("date", "").strip()
    parsed = _parse_date(raw_date)
    if not parsed:
        return False, "Invalid date format. Please use a date like 2026-03-11 or 11-03-2026.", None
    date_ymd = parsed.strftime("%Y-%m-%d")
    payload["date"] = date_ymd
    time_hm = (payload.get("time") or "").strip()
    business_tz = getattr(settings, "google_calendar_timezone", None) or getattr(settings, "business_hours_timezone", None) or "Asia/Kolkata"
    already = await is_slot_already_booked(db, date_ymd, time_hm, business_tz, admin_id=admin_id, exclude_lead_id=exclude_lead_id)
    if already:
        suggestions = await get_suggested_slots(
            db, date_ymd, time_hm, business_tz, max_suggestions=4, admin_id=admin_id
        )
        if suggestions:
            parts = [f"{d} at {t}" for d, t in suggestions]
            return False, "This time slot is already booked. Suggested alternatives: " + ", ".join(parts) + ".", None
        return False, "This time slot is already booked. Please choose another date or time (e.g. 30 minutes later or another day).", None
    return await create_booking_via_calendar(payload, admin_id=admin_id)


async def update_lead_booking_from_voice(
    conversation_id: str, payload: dict, booking_link: Optional[str] = None
) -> Tuple[bool, Optional[str]]:
    """
    After a voice-call booking, update the lead's booking_status and booking_link.
    booking_link is the calendar event URL from create_booking_via_calendar; if not set, falls back to booking_page_url.
    Returns (True, lead_id) if the lead was updated, (False, None) otherwise.
    """
    required = {"name", "email", "date", "time"}
    if not all(payload.get(k) for k in required):
        return False, None
    try:
        async with AsyncSessionLocal() as db:
            conv_result = await db.execute(
                select(Conversation).where(Conversation.id == conversation_id)
            )
            conv = conv_result.scalar_one_or_none()
            if not conv or not conv.lead_id:
                logger.info("Voice booking: no lead linked to conversation %s", conversation_id)
                return False, None
            lead_result = await db.execute(select(Lead).where(Lead.id == conv.lead_id))
            lead = lead_result.scalar_one_or_none()
            if not lead:
                return False, None
            calendar_tz = getattr(settings, "google_calendar_timezone", None) or "Asia/Kolkata"
            slot_utc = _slot_start_utc(payload["date"], payload["time"], calendar_tz)
            if conv.admin_id and not lead.admin_id:
                lead.admin_id = conv.admin_id
            lead.booking_status = "confirmed"
            lead.status = LeadStatus.BOOKED
            lead.booking_link = booking_link or getattr(settings, "booking_page_url", None)
            lead.booked_at = datetime.utcnow()
            if slot_utc is not None:
                lead.booking_slot_start = slot_utc
            await db.commit()
            logger.info("Voice booking: updated lead %s (conversation %s)", lead.id, conversation_id)
            from app.api.admin_leads_realtime import notify_leads_updated_for_lead

            await notify_leads_updated_for_lead(str(lead.id))
            return True, str(lead.id)
    except Exception as e:
        logger.exception("Voice booking: failed to update lead for conversation %s: %s", conversation_id, e)
        return False, None


@router.post("/book-webhook")
async def book_via_webhook(payload: VoiceBookingPayload, db: AsyncSession = Depends(get_db)):
    """
    Create a calendar event for a voice-style booking. Expects JSON:
    { "name", "email", "date": "YYYY-MM-DD", "time": "HH:MM" }.
    Returns booking_link (calendar event URL) on success.
    Rejects if the same date+time slot is already booked.
    """
    data = payload.model_dump()
    success, message, booking_link = await create_booking_via_calendar_checked(db, data, admin_id=None)
    if not success:
        raise HTTPException(status_code=400, detail=message)
    calendar_tz = getattr(settings, "google_calendar_timezone", None) or "Asia/Kolkata"
    slot_utc = _slot_start_utc(data["date"], data["time"], calendar_tz)
    if slot_utc:
        await create_booking_record(
            db,
            name=data["name"],
            email=data["email"],
            booking_slot_start_utc=slot_utc,
            source="webhook",
            phone=data.get("phone"),
            booking_link=booking_link,
        )
    return {"success": True, "message": message, "booking_link": booking_link}


class AvailabilitySlot(BaseModel):
    """Available time slot."""
    start_time: str
    end_time: str
    spots_available: int = 1


class BookingRequest(BaseModel):
    """Booking request."""
    lead_id: str
    slot_start: str  # ISO datetime
    event_type: Optional[str] = None
    notes: Optional[str] = None


class BookingResponse(BaseModel):
    """Booking response."""
    success: bool
    booking_id: Optional[str]
    booking_url: Optional[str]
    confirmation_email_sent: bool
    message: str


@router.get("/availability")
async def get_availability(
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    event_type: Optional[str] = None,
):
    """
    Get available time slots from Calendly.
    
    If Calendly is not configured, returns mock availability.
    """
    # Check if Calendly is configured
    if not settings.calendly_api_key:
        # Return mock availability for testing
        from datetime import timedelta
        
        slots = []
        base_date = start_date or date.today()
        
        
        for day_offset in range(7):
            current_date = base_date + timedelta(days=day_offset)
            # Skip weekends
            if current_date.weekday() >= 5:
                continue
            
            # Generate slots between 9 AM and 5 PM
            for hour in [9, 10, 11, 14, 15, 16]:
                slot_start = datetime.combine(current_date, datetime.min.time().replace(hour=hour))
                slot_end = slot_start + timedelta(hours=1)
                slots.append(
                    AvailabilitySlot(
                        start_time=slot_start.isoformat(),
                        end_time=slot_end.isoformat(),
                        spots_available=1,
                    )
                )
        
        return {
            "source": "mock",
            "message": "Calendly not configured - showing mock availability",
            "slots": slots,
        }
    
    # Real Calendly integration
    from app.integrations.calendly import get_calendly_availability
    
    slots = await get_calendly_availability(
        start_date=start_date,
        end_date=end_date,
        event_type=event_type,
    )
    
    return {
        "source": "calendly",
        "slots": slots,
    }


def _parse_slot_start_iso(slot_start: str) -> Optional[datetime]:
    """Parse ISO datetime string to naive UTC datetime."""
    if not slot_start or not slot_start.strip():
        return None
    try:
        s = slot_start.strip().replace("Z", "+00:00")
        slot_dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    if slot_dt.tzinfo:
        slot_utc = slot_dt.astimezone(ZoneInfo("UTC")).replace(tzinfo=None)
    else:
        slot_utc = slot_dt
    return slot_utc


@router.post("/book", response_model=BookingResponse)
async def book_appointment(
    request: BookingRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Book an appointment for a lead.
    Rejects if the slot is already booked; stores every booking in the bookings table.
    """
    # Get lead (Lead.id is String(36); use string to avoid PostgreSQL varchar vs uuid error)
    result = await db.execute(select(Lead).where(Lead.id == str(request.lead_id)))
    lead = result.scalar_one_or_none()
    
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    
    slot_utc = _parse_slot_start_iso(request.slot_start)
    business_tz = getattr(settings, "google_calendar_timezone", None) or getattr(settings, "business_hours_timezone", None) or "Asia/Kolkata"
    if slot_utc:
        tz = ZoneInfo(business_tz)
        utc_tz = ZoneInfo("UTC")
        slot_aware = slot_utc.replace(tzinfo=utc_tz)
        local_dt = slot_aware.astimezone(tz)
        date_ymd = local_dt.strftime("%Y-%m-%d")
        time_hm = local_dt.strftime("%H:%M")
        already = await is_slot_already_booked(
            db, date_ymd, time_hm, business_tz, admin_id=lead.admin_id, exclude_lead_id=str(lead.id)
        )
        if already:
            suggestions = await get_suggested_slots(
                db, date_ymd, time_hm, business_tz, max_suggestions=4, admin_id=lead.admin_id
            )
            if suggestions:
                parts = [f"{d} at {t}" for d, t in suggestions]
                detail = "This time slot is already booked. Suggested alternatives: " + ", ".join(parts)
            else:
                detail = "This time slot is already booked. Please choose another date or time."
            raise HTTPException(status_code=400, detail=detail)
    
    # Check if Calendly is configured
    if not settings.calendly_api_key:
        # Mock booking for testing
        import uuid
        mock_booking_id = str(uuid.uuid4())
        mock_booking_url = f"https://calendly.com/mock-booking/{mock_booking_id}"
        
        # Update lead
        lead.booking_status = "confirmed"
        lead.booking_link = mock_booking_url
        lead.status = LeadStatus.BOOKED
        lead.booked_at = datetime.utcnow()
        if slot_utc:
            lead.booking_slot_start = slot_utc
        await db.commit()
        from app.api.admin_leads_realtime import notify_leads_updated_for_lead

        await notify_leads_updated_for_lead(str(lead.id))
        if slot_utc:
            await create_booking_record(
                db,
                name=lead.name,
                email=lead.email,
                booking_slot_start_utc=slot_utc,
                source="schedule_api",
                lead_id=str(lead.id),
                admin_id=lead.admin_id,
                phone=lead.phone,
                booking_link=mock_booking_url,
            )
        
        return BookingResponse(
            success=True,
            booking_id=mock_booking_id,
            booking_url=mock_booking_url,
            confirmation_email_sent=False,
            message="Mock booking created (Calendly not configured)",
        )
    
    # Real Calendly booking
    from app.integrations.calendly import create_calendly_booking
    
    try:
        booking = await create_calendly_booking(
            email=lead.email,
            name=lead.name,
            slot_start=request.slot_start,
            event_type=request.event_type,
            notes=request.notes,
        )
        
        # Update lead
        lead.booking_status = "confirmed"
        lead.booking_link = booking.get("uri")
        lead.status = LeadStatus.BOOKED
        lead.booked_at = datetime.utcnow()
        if slot_utc:
            lead.booking_slot_start = slot_utc
        await db.commit()
        from app.api.admin_leads_realtime import notify_leads_updated_for_lead

        await notify_leads_updated_for_lead(str(lead.id))
        if slot_utc:
            await create_booking_record(
                db,
                name=lead.name,
                email=lead.email,
                booking_slot_start_utc=slot_utc,
                source="schedule_api",
                lead_id=str(lead.id),
                admin_id=lead.admin_id,
                phone=lead.phone,
                booking_link=booking.get("uri"),
            )
        
        return BookingResponse(
            success=True,
            booking_id=booking.get("uuid"),
            booking_url=booking.get("uri"),
            confirmation_email_sent=True,
            message="Appointment booked successfully",
        )
        
    except Exception as e:
        return BookingResponse(
            success=False,
            booking_id=None,
            booking_url=None,
            confirmation_email_sent=False,
            message=f"Booking failed: {str(e)}",
        )


@router.delete("/book/{booking_id}")
async def cancel_booking(
    booking_id: str,
    reason: Optional[str] = None,
):
    """Cancel a booking."""
    if not settings.calendly_api_key:
        return {
            "success": True,
            "message": "Mock cancellation (Calendly not configured)",
        }
    
    from app.integrations.calendly import cancel_calendly_booking
    
    try:
        await cancel_calendly_booking(booking_id, reason)
        return {
            "success": True,
            "message": "Booking cancelled successfully",
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/event-types")
async def list_event_types():
    """List available Calendly event types."""
    if not settings.calendly_api_key:
        # Mock event types
        return {
            "source": "mock",
            "event_types": [
                {
                    "name": "30 Minute Meeting",
                    "duration": 30,
                    "slug": "30min",
                },
                {
                    "name": "60 Minute Consultation",
                    "duration": 60,
                    "slug": "60min-consultation",
                },
            ],
        }
    
    from app.integrations.calendly import get_calendly_event_types
    
    event_types = await get_calendly_event_types()
    return {
        "source": "calendly",
        "event_types": event_types,
    }
