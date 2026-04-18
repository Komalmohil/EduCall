"""Singleton-style app settings for Google Calendar (uploaded JSON path + calendar ID)."""

from datetime import datetime

from sqlalchemy import Column, DateTime, Integer, String, Text

from app.db.database import Base


class GoogleCalendarAppSettings(Base):
    """
    Single row (id=1): credentials file path relative to backend root, and calendar ID.
    When set, these override GOOGLE_CALENDAR_CREDENTIALS_FILE / GOOGLE_CALENDAR_ID from .env.
    """

    __tablename__ = "google_calendar_app_settings"

    id = Column(Integer, primary_key=True)  # always 1
    credentials_relative_path = Column(String(512), nullable=True)
    google_calendar_id = Column(String(255), nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
