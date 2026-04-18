"""Resolve default outbound bot from config (ID or name)."""

from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.bot import Bot


async def resolve_default_outbound_bot_id(db: AsyncSession) -> Optional[str]:
    """
    Return the bot ID to use for outbound calls when none is specified.
    Order: (1) Bot marked "default for calls" in the UI (is_default_for_calls), (2) env default_outbound_bot_id, (3) env default_outbound_bot_name.
    """
    # Prefer the bot marked as default for calls in Admin → Bots (so you can change it without editing .env)
    row = await db.execute(
        select(Bot.id).where(Bot.is_default_for_calls == True).limit(1)
    )
    first = row.first()
    if first:
        return str(first[0])
    if settings.default_outbound_bot_id and str(settings.default_outbound_bot_id).strip():
        return str(settings.default_outbound_bot_id).strip()
    name = getattr(settings, "default_outbound_bot_name", None) or None
    if not name or not str(name).strip():
        return None
    result = await db.execute(
        select(Bot.id).where(Bot.name == str(name).strip()).limit(1)
    )
    row = result.first()
    return str(row[0]) if row else None
