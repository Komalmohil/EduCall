"""Per-admin Google Calendar: uploaded service-account path and calendar ID override .env / legacy app row."""

from datetime import datetime

from sqlalchemy import Column, DateTime, ForeignKey, String

from app.db.database import Base


class AdminGoogleCalendarCredentials(Base):
    """
    One row per admin. NULL columns fall back to legacy google_calendar_app_settings (id=1), then .env.
    """

    __tablename__ = "admin_google_calendar_credentials"

    admin_id = Column(String(36), ForeignKey("admin_users.id"), primary_key=True)
    credentials_relative_path = Column(String(512), nullable=True)
    google_calendar_id = Column(String(255), nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
