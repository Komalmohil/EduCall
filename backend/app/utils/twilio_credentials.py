"""Resolve Twilio Account SID, auth token, and caller ID: per-admin DB overrides with .env fallback."""

from typing import Optional, Tuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.admin_twilio_credentials import AdminTwilioCredentials


async def resolve_twilio_credentials(
    db: AsyncSession,
    admin_id: Optional[str],
) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """
    Return (account_sid, auth_token, phone_number).
    Starts from Settings; for each field, if the admin has a non-empty override in DB, use it.
    """
    sid = settings.twilio_account_sid
    token = settings.twilio_auth_token
    phone = settings.twilio_phone_number
    aid = (admin_id or "").strip() or None
    if not aid:
        return sid, token, phone
    result = await db.execute(
        select(AdminTwilioCredentials).where(AdminTwilioCredentials.admin_id == aid)
    )
    row = result.scalar_one_or_none()
    if not row:
        return sid, token, phone
    if (row.twilio_account_sid or "").strip():
        sid = row.twilio_account_sid.strip()
    if (row.twilio_auth_token or "").strip():
        token = row.twilio_auth_token.strip()
    if (row.twilio_phone_number or "").strip():
        phone = row.twilio_phone_number.strip()
    return sid, token, phone
