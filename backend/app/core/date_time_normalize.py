"""OpenAI-based date and time normalization for booking (chat and voice)."""

import re
import logging
from datetime import date

from typing import Optional

from app.config import settings

logger = logging.getLogger(__name__)

# When user does not provide a year while booking, use this year (single source of truth with schedule.DEFAULT_BOOKING_YEAR).
DEFAULT_BOOKING_YEAR = 2026


def _normalize_openai_date_output(raw: str) -> Optional[str]:
    """Parse OpenAI date output (YYYY-MM-DD, DD-MM-YYYY, etc.) to YYYY-MM-DD."""
    raw = (raw or "").strip()
    if not raw or raw.upper() == "NONE":
        return None
    m = re.match(r"(\d{4})-(\d{1,2})-(\d{1,2})\b", raw)
    if m:
        try:
            y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
            return date(y, mo, d).strftime("%Y-%m-%d")
        except ValueError:
            pass
    m = re.match(r"(\d{4})/(\d{1,2})/(\d{1,2})\b", raw)
    if m:
        try:
            y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
            return date(y, mo, d).strftime("%Y-%m-%d")
        except ValueError:
            pass
    m = re.match(r"(\d{1,2})[-/](\d{1,2})[-/](\d{4})\b", raw)
    if m:
        a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        for (d, mo) in [(a, b), (b, a)]:
            if 1 <= d <= 31 and 1 <= mo <= 12:
                try:
                    return date(y, mo, d).strftime("%Y-%m-%d")
                except ValueError:
                    continue
    return None


async def normalize_date_with_openai(text: str) -> Optional[str]:
    """
    Use OpenAI to normalize natural date text to YYYY-MM-DD.
    When year is not provided by the user, uses DEFAULT_BOOKING_YEAR (2026) for booking.
    E.g. "25 February", "tomorrow", "next Tuesday" -> dates in 2026 when no year given.
    """
    if not getattr(settings, "openai_api_key", None) or not (text or "").strip():
        return None
    from datetime import date as date_type
    today = date_type.today()
    # Reference "today" in DEFAULT_BOOKING_YEAR so relative dates (tomorrow, next Monday) also use 2026 when year not given
    try:
        ref = date_type(DEFAULT_BOOKING_YEAR, today.month, today.day).strftime("%Y-%m-%d")
    except ValueError:
        # e.g. Feb 29 when DEFAULT_BOOKING_YEAR is not a leap year
        ref = f"{DEFAULT_BOOKING_YEAR}-{today.month:02d}-28"
    prompt = (
        f"Today's date is {ref}. The user said: \"{text.strip()}\"\n\n"
        "If this refers to a single calendar date, reply with ONLY that date in YYYY-MM-DD format. "
        f"When the user does not specify a year, use year {DEFAULT_BOOKING_YEAR}. "
        f"Examples: '25 February' -> {DEFAULT_BOOKING_YEAR}-02-25; 'tomorrow' -> today+1 in YYYY-MM-DD; 'next Monday' -> that date in {DEFAULT_BOOKING_YEAR}. "
        "Reply with exactly: NONE if not a clear date."
    )
    try:
        from openai import AsyncOpenAI
        client = AsyncOpenAI(api_key=settings.openai_api_key)
        response = await client.chat.completions.create(
            model=settings.openai_expansion_model or settings.openai_model,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=25,
            temperature=0,
        )
        raw = (response.choices[0].message.content or "").strip()
        result = _normalize_openai_date_output(raw)
        # If user didn't specify a year, force DEFAULT_BOOKING_YEAR (avoid wrong year e.g. 2022 -> weekend)
        if result and not re.search(r"\b20\d{2}\b", (text or "")):
            try:
                from datetime import datetime as _dt
                parsed = _dt.strptime(result, "%Y-%m-%d").date()
                result = parsed.replace(year=DEFAULT_BOOKING_YEAR).strftime("%Y-%m-%d")
            except (ValueError, TypeError):
                pass
        return result
    except Exception as e:
        logger.warning("OpenAI date normalize failed: %s", e)
        return None


def _normalize_openai_time_output(raw: str) -> Optional[str]:
    """Parse OpenAI time output to HH:MM (24h)."""
    raw = (raw or "").strip().upper()
    if not raw or raw == "NONE":
        return None
    m = re.match(r"(\d{1,2}):(\d{2})\b", raw)
    if m:
        h, mi = int(m.group(1)), int(m.group(2))
        if 0 <= h <= 23 and 0 <= mi <= 59:
            return f"{h:02d}:{mi:02d}"
    m = re.match(r"(\d{1,2})\b", raw)
    if m:
        h = int(m.group(1))
        if 0 <= h <= 23:
            return f"{h:02d}:00"
    return None


async def normalize_time_with_openai(text: str) -> Optional[str]:
    """
    Use OpenAI to normalize natural time text to HH:MM (24h).
    E.g. "3 pm", "10:30 AM", "half past three" -> "15:00", "10:30", "15:30".
    """
    if not getattr(settings, "openai_api_key", None) or not (text or "").strip():
        return None
    # Don't treat date phrases as time
    if re.search(
        r"\b(january|february|march|april|may|june|july|august|september|october|november|december)\b",
        text.strip().lower(),
    ):
        return None
    prompt = (
        f"The user said: \"{text.strip()}\"\n\n"
        "We need a time of day. If the user gave a time, reply with ONLY 24h HH:MM (e.g. 14:30, 09:00). "
        "If they said a date (e.g. month name) or no clear time, reply exactly: NONE"
    )
    try:
        from openai import AsyncOpenAI
        client = AsyncOpenAI(api_key=settings.openai_api_key)
        response = await client.chat.completions.create(
            model=settings.openai_expansion_model or settings.openai_model,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=10,
            temperature=0,
        )
        raw = (response.choices[0].message.content or "").strip()
        return _normalize_openai_time_output(raw)
    except Exception as e:
        logger.warning("OpenAI time normalize failed: %s", e)
        return None
