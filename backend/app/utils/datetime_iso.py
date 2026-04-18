"""Serialize datetimes as ISO 8601 with explicit UTC (Z) for API responses."""

from datetime import datetime
from typing import Optional


def iso_utc(dt: Optional[datetime]) -> Optional[str]:
    """
    Return ISO 8601 string for API. Naive datetimes (stored as UTC) get 'Z' suffix
    so clients parse them as UTC and display correctly in local timezone.
    """
    if dt is None:
        return None
    s = dt.isoformat()
    if dt.tzinfo is None and not s.endswith("Z"):
        return s + "Z"
    return s
