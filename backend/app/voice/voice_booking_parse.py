"""
Date/time parsing for voice booking (Twilio Conversation Relay + Media Stream).

STT often returns commas and month names: "7, April, 2026", "In 9 April 2026", "10:00 a.m."
"""

from __future__ import annotations

import logging
import re
from datetime import date, timedelta
from typing import Optional

logger = logging.getLogger(__name__)

DEFAULT_BOOKING_YEAR = 2026

_MONTH_NAMES = (
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
)
_MONTH_PATTERN = "|".join(_MONTH_NAMES)
_MONTH_TO_NUM = {name: i + 1 for i, name in enumerate(_MONTH_NAMES)}
_MONTH_TO_NUM.update(
    {
        "jan": 1,
        "feb": 2,
        "mar": 3,
        "apr": 4,
        "jun": 6,
        "jul": 7,
        "aug": 8,
        "sep": 9,
        "sept": 9,
        "oct": 10,
        "nov": 11,
        "dec": 12,
    }
)


def _month_num(token: str) -> Optional[int]:
    t = (token or "").strip().lower().rstrip(".")
    return _MONTH_TO_NUM.get(t)


def normalize_voice_date_input(text: str) -> str:
    """Lowercase, drop commas, collapse spaces, strip leading in/on/for."""
    t = text.strip().lower().replace(",", " ")
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"^(in|on|for|at)\s+", "", t)
    return t


def parse_booking_date(text: str, default_year: int = DEFAULT_BOOKING_YEAR) -> Optional[str]:
    """
    Parse user / STT text to YYYY-MM-DD.
    Handles numeric forms, tomorrow/today, weekdays, and month names (e.g. 7 april 2026, april 7th).
    """
    t = normalize_voice_date_input(text)
    if not t:
        return None
    today = date.today()

    # YYYY-MM-DD
    m = re.match(r"(\d{4})-(\d{1,2})-(\d{1,2})\b", t)
    if m:
        try:
            y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
            return date(y, mo, d).strftime("%Y-%m-%d")
        except ValueError:
            pass

    # dd-mm-yyyy or dd/mm/yyyy (day first, common outside US)
    m = re.match(r"(\d{1,2})[-/](\d{1,2})[-/](\d{4})\b", t)
    if m:
        try:
            d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
            return date(y, mo, d).strftime("%Y-%m-%d")
        except ValueError:
            pass

    # dd-mm-yy
    m = re.match(r"(\d{1,2})[-/](\d{1,2})[-/](\d{2})\b", t)
    if m:
        try:
            d, mo, yy = int(m.group(1)), int(m.group(2)), int(m.group(3))
            y = 2000 + yy if yy < 100 else yy
            return date(y, mo, d).strftime("%Y-%m-%d")
        except ValueError:
            pass

    # dd-mm or mm-dd (no year)
    m = re.match(r"(\d{1,2})[-/](\d{1,2})\b", t)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        for d, mo in [(a, b), (b, a)]:
            try:
                if 1 <= d <= 31 and 1 <= mo <= 12:
                    return date(default_year, mo, d).strftime("%Y-%m-%d")
            except ValueError:
                continue

    # "7 april 2026", "7th april 2026", "07 april"
    m = re.search(
        rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MONTH_PATTERN})\b(?:\s+(\d{{4}}))?",
        t,
    )
    if m:
        d = int(m.group(1))
        mo = _month_num(m.group(2))
        y = int(m.group(3)) if m.group(3) else default_year
        if mo:
            try:
                return date(y, mo, d).strftime("%Y-%m-%d")
            except ValueError:
                pass

    # "april 7 2026", "april 7th", "april seventh" — seventh not handled; 7th yes
    m = re.search(
        rf"\b({_MONTH_PATTERN})\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?:\s+(\d{{4}}))?",
        t,
    )
    if m:
        mo = _month_num(m.group(1))
        d = int(m.group(2))
        y = int(m.group(3)) if m.group(3) else default_year
        if mo:
            try:
                return date(y, mo, d).strftime("%Y-%m-%d")
            except ValueError:
                pass

    if "tomorrow" in t:
        return (today + timedelta(days=1)).strftime("%Y-%m-%d")
    if "today" in t:
        return today.strftime("%Y-%m-%d")

    weekdays = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
    for i, day in enumerate(weekdays):
        if day in t and ("next " in t or "this " in t or t.startswith(day)):
            current = today.weekday()
            target = i
            delta = (target - current) % 7
            if "next " in t and delta == 0:
                delta = 7
            d = today + timedelta(days=delta)
            return d.strftime("%Y-%m-%d")

    # Legacy: any weekday name → next occurrence (relay had this)
    days = {"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6}
    for name, wd in days.items():
        if name in t:
            days_ahead = (wd - today.weekday() + 7) % 7 or 7
            return (today + timedelta(days=days_ahead)).strftime("%Y-%m-%d")

    return None


def _normalize_openai_date(raw: str) -> Optional[str]:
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
        for d, mo in [(a, b), (b, a)]:
            if 1 <= d <= 31 and 1 <= mo <= 12:
                try:
                    return date(y, mo, d).strftime("%Y-%m-%d")
                except ValueError:
                    continue
    return None


async def parse_booking_date_openai(text: str, *, api_key: str, model: str) -> Optional[str]:
    """LLM fallback when regex cannot parse the date."""
    if not api_key or not (text or "").strip():
        return None
    today = date.today()
    ref = today.strftime("%Y-%m-%d")
    prompt = (
        f"Today's date is {ref}. The user said: \"{text.strip()}\"\n\n"
        "If this refers to a single calendar date, reply with ONLY that date in YYYY-MM-DD format. "
        "Examples: 'five March' or '5 March' -> use year 2026 if not specified; '7 April 2026' -> 2026-04-07. "
        "Reply with exactly: NONE if not a clear date."
    )
    try:
        from openai import AsyncOpenAI

        client = AsyncOpenAI(api_key=api_key)
        response = await client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=25,
            temperature=0,
        )
        raw = (response.choices[0].message.content or "").strip()
        return _normalize_openai_date(raw)
    except Exception as e:
        logger.warning("OpenAI date parse failed: %s", e)
        return None


def parse_booking_time(text: str) -> Optional[str]:
    """
    Parse natural time to HH:MM (24h). Handles 10:00 a.m., 2 PM, 14:00, spoken numbers (after word replace).
    """
    t0 = text.strip().lower()
    # Collapse a.m. / p.m. so "has_am" detection works (STT often adds dots)
    t0 = re.sub(r"\ba\.?\s*m\.?\b", " am ", t0, flags=re.I)
    t0 = re.sub(r"\bp\.?\s*m\.?\b", " pm ", t0, flags=re.I)
    t = t0.replace(".", "")
    t = re.sub(r"^\s*at\s+", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    if not t:
        return None
    if re.search(rf"\b({_MONTH_PATTERN})\b", t):
        return None

    WORD_TO_NUM = {
        "one": 1,
        "two": 2,
        "three": 3,
        "four": 4,
        "five": 5,
        "six": 6,
        "seven": 7,
        "eight": 8,
        "nine": 9,
        "ten": 10,
        "eleven": 11,
        "twelve": 12,
        "thirteen": 13,
        "fourteen": 14,
        "fifteen": 15,
        "sixteen": 16,
        "seventeen": 17,
        "eighteen": 18,
        "nineteen": 19,
        "twenty": 20,
    }
    for word in sorted(WORD_TO_NUM.keys(), key=len, reverse=True):
        t = re.sub(rf"\b{re.escape(word)}\b", str(WORD_TO_NUM[word]), t)

    has_pm = "pm" in t
    has_am = "am" in t

    def _apply_am_pm(h: int) -> int:
        if has_pm and 1 <= h <= 11:
            return h + 12
        if has_pm and h == 12:
            return 12
        if has_am and h == 12:
            return 0
        if has_am and 1 <= h <= 11:
            return h
        return h

    m = re.search(r"(\d{1,2}):(\d{2})\s*(am|pm)?", t, re.I)
    if m:
        h, mi = int(m.group(1)), int(m.group(2))
        if m.group(3):
            suf = m.group(3).lower()
            if suf == "pm" and 1 <= h <= 11:
                h += 12
            elif suf == "am" and h == 12:
                h = 0
        else:
            h = _apply_am_pm(h)
        if 0 <= h <= 23 and 0 <= mi <= 59:
            return f"{h:02d}:{mi:02d}"

    if "noon" in t or "midday" in t:
        return "12:00"

    m = re.search(r"(\d{1,2})\s*(?:o'clock|oclock)?\s*(am|pm)?", t, re.I)
    if m:
        h = int(m.group(1))
        if m.group(2):
            suf = m.group(2).lower()
            if suf == "pm" and 1 <= h <= 11:
                h += 12
            elif suf == "am" and h == 12:
                h = 0
        elif has_am or has_pm:
            h = _apply_am_pm(h)
        else:
            if 1 <= h <= 7:
                h += 12
            elif h == 8:
                h = 8
            elif h == 12:
                h = 12
        if 0 <= h <= 23:
            return f"{h:02d}:00"

    m = re.search(r"\b(\d{1,2})\b", t)
    if m and not (has_am or has_pm):
        h = int(m.group(1))
        if 13 <= h <= 23:
            return f"{h:02d}:00"
        if 1 <= h <= 7:
            return f"{h + 12:02d}:00"
        if 8 <= h <= 12:
            return f"{h:02d}:00"

    return None


async def parse_booking_time_openai(text: str, *, api_key: str, model: str) -> Optional[str]:
    if not api_key or not (text or "").strip():
        return None
    if re.search(rf"\b({_MONTH_PATTERN})\b", text.strip().lower()):
        return None
    prompt = (
        f"The user said: \"{text.strip()}\"\n\n"
        "We need a time of day (e.g. 2 PM, 10 AM). If the user gave a time, reply with ONLY 24h HH:MM. "
        "If they said a date or no clear time, reply exactly: NONE"
    )
    try:
        from openai import AsyncOpenAI

        client = AsyncOpenAI(api_key=api_key)
        response = await client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=10,
            temperature=0,
        )
        raw = (response.choices[0].message.content or "").strip().upper()
        if raw == "NONE" or not raw:
            return None
        m = re.match(r"(\d{1,2}):(\d{2})\b", raw)
        if m:
            h, mi = int(m.group(1)), int(m.group(2))
            if 0 <= h <= 23 and 0 <= mi <= 59:
                return f"{h:02d}:{mi:02d}"
    except Exception as e:
        logger.warning("OpenAI time parse failed: %s", e)
    return None
