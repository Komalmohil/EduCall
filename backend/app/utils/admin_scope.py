"""Resolve admin_id for multi-tenant voice, calendar, and Twilio when the lead row has no admin_id."""

from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.bot import Bot
from app.models.conversation import Conversation
from app.models.lead import Lead


def _norm_id(v: Any) -> Optional[str]:
    if v is None:
        return None
    s = str(v).strip()
    return s or None


async def resolve_admin_id_for_lead_and_bot(
    db: AsyncSession,
    *,
    lead_admin_id: Any,
    bot_id: Optional[Any],
) -> Optional[str]:
    """
    Prefer lead.admin_id; if missing, use the bot's owner admin_id.
    Website / webhook leads often have admin_id NULL; the outbound bot still belongs to an admin.
    """
    aid = _norm_id(lead_admin_id)
    if aid:
        return aid
    bid = _norm_id(bot_id)
    if not bid:
        return None
    r = await db.execute(select(Bot.admin_id).where(Bot.id == bid))
    row = r.first()
    return _norm_id(row[0]) if row else None


async def resolve_admin_id_from_conversation(db: AsyncSession, conv: Conversation) -> Optional[str]:
    """Best-effort admin for calendar/Twilio: conversation, then lead, then bot owner."""
    aid = _norm_id(getattr(conv, "admin_id", None))
    if aid:
        return aid
    lid = _norm_id(getattr(conv, "lead_id", None))
    if lid:
        r = await db.execute(select(Lead.admin_id).where(Lead.id == lid))
        row = r.first()
        aid = _norm_id(row[0]) if row else None
        if aid:
            return aid
    bid = _norm_id(getattr(conv, "bot_id", None))
    if not bid:
        return None
    r = await db.execute(select(Bot.admin_id).where(Bot.id == bid))
    row = r.first()
    return _norm_id(row[0]) if row else None
