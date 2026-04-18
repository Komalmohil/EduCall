"""Google Calendar integration for creating events and returning booking links."""

import asyncio
import logging
import os
from pathlib import Path
from typing import Optional, Tuple

from app.config import settings

logger = logging.getLogger(__name__)

# Backend root = directory containing the 'app' package (so credentials path is same regardless of CWD)
_BACKEND_ROOT = Path(__file__).resolve().parent.parent.parent


def _resolve_credentials_path(credentials_path: Optional[str]) -> Optional[str]:
    """
    Resolve credentials path so it works the same on every machine (e.g. yours and your peer's).
    - If path is absolute, use as-is.
    - If path is relative, resolve relative to the backend root (directory containing app/),
      so e.g. 'google-calendar-credentials.json' or 'backend/google-calendar-credentials.json'
      always points to the same file no matter where the process was started from.
    """
    if not credentials_path or not str(credentials_path).strip():
        return None
    path = str(credentials_path).strip()
    if os.path.isabs(path):
        return path
    # Relative: resolve from backend root so everyone gets the same result
    resolved = (_BACKEND_ROOT / path).resolve()
    return str(resolved)


def _raw_credentials_file_exists(raw_path: Optional[str]) -> bool:
    """True if raw path (as stored in DB or .env) resolves to a readable file."""
    if not raw_path or not str(raw_path).strip():
        return False
    resolved = _resolve_credentials_path(str(raw_path).strip())
    return bool(resolved and os.path.isfile(resolved))


def _first_existing_credentials_path(*candidates: Optional[str]) -> Optional[str]:
    """Return the first candidate whose resolved path exists on disk."""
    for c in candidates:
        if c and _raw_credentials_file_exists(c):
            return str(c).strip()
    return None


def _create_event_sync(
    name: str,
    email: str,
    date_ymd: str,
    time_hm: str,
    timezone: str,
    duration_minutes: int = 60,
    calendar_id: str = "primary",
    credentials_path: Optional[str] = None,
) -> Tuple[bool, str, Optional[str]]:
    """
    Create a Google Calendar event (sync). Returns (success, message, booking_link).
    date_ymd: YYYY-MM-DD, time_hm: HH:MM (24h). booking_link is the event htmlLink.
    """
    raw_path = credentials_path or getattr(settings, "google_calendar_credentials_file", None)
    if not raw_path or not str(raw_path).strip():
        return False, "Google Calendar credentials not configured", None
    credentials_path = _resolve_credentials_path(raw_path)
    if not credentials_path:
        return False, "Google Calendar credentials not configured", None
    path_exists = os.path.isfile(credentials_path)
    logger.info(
        "Google Calendar booking: credentials_path=%s (resolved from %s), exists=%s, calendar_id=%s",
        credentials_path,
        raw_path,
        path_exists,
        calendar_id or getattr(settings, "google_calendar_id", None) or "primary",
    )
    if not path_exists:
        return False, (
            "Google Calendar credentials file not found at: %s. "
            "Use an absolute path or a path relative to the backend folder (e.g. google-calendar-credentials.json). "
            "Ensure the file is in the same place on every machine (e.g. backend/google-calendar-credentials.json)."
            % credentials_path
        ), None
    calendar_id = calendar_id or getattr(settings, "google_calendar_id", None) or "primary"
    try:
        from google.oauth2 import service_account
        from googleapiclient.discovery import build
    except ImportError:
        return False, "google-api-python-client and google-auth not installed", None

    try:
        scopes = ["https://www.googleapis.com/auth/calendar.events"]
        creds = service_account.Credentials.from_service_account_file(
            credentials_path, scopes=scopes
        )
        service = build("calendar", "v3", credentials=creds, cache_discovery=False)

        # Build start/end in the given timezone (Google expects dateTime + timeZone)
        # date_ymd = "2026-02-21", time_hm = "14:00" or "14:30" or "14" (hour only)
        from datetime import datetime, timedelta
        from zoneinfo import ZoneInfo
        time_hm = (time_hm or "").strip()
        if ":" not in time_hm and time_hm.isdigit():
            time_hm = f"{int(time_hm):02d}:00"
        elif ":" in time_hm:
            h, _, m = time_hm.partition(":")
            time_hm = f"{int(h or 0):02d}:{int(m or 0):02d}"
        tz = ZoneInfo(timezone)
        start_dt = datetime.strptime(f"{date_ymd} {time_hm}", "%Y-%m-%d %H:%M").replace(tzinfo=tz)
        end_dt = start_dt + timedelta(minutes=duration_minutes)
        start_rfc = start_dt.strftime("%Y-%m-%dT%H:%M:%S")
        end_rfc = end_dt.strftime("%Y-%m-%dT%H:%M:%S")

        # Do not add attendees: service accounts get 403 "cannot invite attendees without Domain-Wide Delegation"
        # timezone is sent so the event is marked in that zone (e.g. Asia/Kolkata for Indian time)
        body = {
            "summary": f"Meeting with {name}",
            "description": f"Booked via voice/assistant. Contact: {email}. Time zone: {timezone}.",
            "start": {"dateTime": start_rfc, "timeZone": timezone},
            "end": {"dateTime": end_rfc, "timeZone": timezone},
        }
        logger.info(
            "Google Calendar insert: calendarId=%s timeZone=%s start=%s end=%s",
            calendar_id, timezone, start_rfc, end_rfc,
        )
        event = service.events().insert(calendarId=calendar_id, body=body).execute()
        link = event.get("htmlLink")
        event_id = event.get("id")
        # Log full API result for debugging (summary, id, link, which calendar)
        logger.info(
            "Google Calendar API result: id=%s calendarId=%s htmlLink=%s summary=%s start=%s end=%s",
            event_id,
            event.get("organizer", {}).get("email") or calendar_id,
            link,
            event.get("summary"),
            event.get("start"),
            event.get("end"),
        )
        if link:
            return True, "Event created", link
        return True, "Event created (no link)", None
    except FileNotFoundError:
        logger.error(
            "Google Calendar credentials file not found: resolved_path=%s (original=%s). "
            "Ensure the file exists and GOOGLE_CALENDAR_CREDENTIALS_FILE is correct on this machine.",
            credentials_path,
            raw_path,
        )
        return False, (
            "Google Calendar credentials file not found at: %s. "
            "Copy the same credentials file to this machine and set GOOGLE_CALENDAR_CREDENTIALS_FILE to its path (e.g. google-calendar-credentials.json in the backend folder)."
            % credentials_path
        ), None
    except Exception as e:
        err_msg = str(e)
        logger.exception("Google Calendar create event failed: %s", e)
        try:
            from googleapiclient.errors import HttpError
            import json
            if isinstance(e, HttpError) and getattr(e, "content", None):
                data = json.loads(e.content.decode())
                err_msg = data.get("error", {}).get("message", err_msg)
        except Exception:
            pass
        return False, err_msg, None


async def resolve_google_calendar_for_booking(admin_id: Optional[str] = None) -> Tuple[Optional[str], str]:
    """
    Credentials path (relative or absolute, as stored) and calendar ID.

    With admin_id: use that admin's calendar only when both a credentials file path and
    google_calendar_id (e.g. their Gmail / calendar email) are set and the file exists.
    Otherwise use app-wide defaults (GoogleCalendarAppSettings id=1, then .env) so bookings
    are not split across mismatched creds vs calendar.
    """
    admin_rel: Optional[str] = None
    admin_cal: Optional[str] = None
    if admin_id:
        try:
            from sqlalchemy import select
            from app.db.database import AsyncSessionLocal
            from app.models.admin_google_calendar_credentials import AdminGoogleCalendarCredentials

            async with AsyncSessionLocal() as db:
                r = await db.execute(
                    select(AdminGoogleCalendarCredentials).where(
                        AdminGoogleCalendarCredentials.admin_id == admin_id
                    )
                )
                row = r.scalar_one_or_none()
                if row:
                    admin_rel = (row.credentials_relative_path or "").strip() or None
                    admin_cal = (row.google_calendar_id or "").strip() or None
        except Exception:
            logger.debug("admin_google_calendar_credentials read failed", exc_info=True)

    legacy_rel: Optional[str] = None
    legacy_cal: Optional[str] = None
    try:
        from sqlalchemy import select
        from app.db.database import AsyncSessionLocal
        from app.models.google_calendar_app_settings import GoogleCalendarAppSettings

        async with AsyncSessionLocal() as db:
            r = await db.execute(select(GoogleCalendarAppSettings).where(GoogleCalendarAppSettings.id == 1))
            row = r.scalar_one_or_none()
            if row:
                legacy_rel = (row.credentials_relative_path or "").strip() or None
                legacy_cal = (row.google_calendar_id or "").strip() or None
    except Exception:
        logger.debug("google_calendar_app_settings read failed", exc_info=True)

    env_creds = getattr(settings, "google_calendar_credentials_file", None)
    env_creds = str(env_creds).strip() if env_creds else None
    env_cal = getattr(settings, "google_calendar_id", None)
    env_cal = str(env_cal).strip() if env_cal else None

    if admin_id and admin_rel and admin_cal and _raw_credentials_file_exists(admin_rel):
        return admin_rel, admin_cal
    if admin_id and (admin_rel or admin_cal):
        logger.info(
            "Google Calendar: admin %s missing complete calendar config (path set=%s, cal set=%s, file exists=%s); using app default",
            admin_id,
            bool(admin_rel),
            bool(admin_cal),
            _raw_credentials_file_exists(admin_rel) if admin_rel else False,
        )

    creds = _first_existing_credentials_path(legacy_rel, env_creds)
    if creds is None:
        creds = legacy_rel or env_creds
    else:
        preferred = legacy_rel or env_creds
        if preferred and preferred != creds:
            logger.info(
                "Google Calendar: skipping missing credentials path %r; using %r instead",
                preferred,
                creds,
            )

    cal = legacy_cal or env_cal or "primary"
    return creds, cal


async def create_calendar_event(
    name: str,
    email: str,
    date_ymd: str,
    time_hm: str,
    timezone: Optional[str] = None,
    duration_minutes: int = 60,
    admin_id: Optional[str] = None,
) -> Tuple[bool, str, Optional[str]]:
    """
    Create a calendar event and return (success, message, booking_link).
    date_ymd: YYYY-MM-DD, time_hm: HH:MM (24h). booking_link is the Google Calendar event URL.
    """
    tz = timezone or getattr(settings, "google_calendar_timezone", None) or "Asia/Kolkata"
    creds_path, calendar_id = await resolve_google_calendar_for_booking(admin_id)
    return await asyncio.to_thread(
        _create_event_sync,
        name=name,
        email=email,
        date_ymd=date_ymd,
        time_hm=time_hm,
        timezone=tz,
        duration_minutes=duration_minutes,
        calendar_id=calendar_id,
        credentials_path=creds_path,
    )
