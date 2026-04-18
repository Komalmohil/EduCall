"""Per-admin Twilio credentials stored in DB; unset fields fall back to app config (.env)."""

from datetime import datetime

from sqlalchemy import Column, DateTime, ForeignKey, String, Text

from app.db.database import Base


class AdminTwilioCredentials(Base):
    """
    Optional Twilio overrides for an admin.
    Each column may be NULL: then the corresponding value from Settings (.env) is used.
    """

    __tablename__ = "admin_twilio_credentials"

    admin_id = Column(String(36), ForeignKey("admin_users.id"), primary_key=True)
    twilio_account_sid = Column(String(64), nullable=True)
    twilio_auth_token = Column(Text, nullable=True)
    twilio_phone_number = Column(String(32), nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
