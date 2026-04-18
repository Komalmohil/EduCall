"""AppSetting model — persists admin-configurable settings in the database.

These override env vars at runtime. Sensitive values (API keys, tokens, passwords)
are stored encrypted using Fernet symmetric encryption.
"""
from datetime import datetime

from sqlalchemy import Column, DateTime, String, Text

from app.db.database import Base


class AppSetting(Base):
    __tablename__ = "app_settings"

    key = Column(String(255), primary_key=True)
    value = Column(Text, nullable=True)       # Fernet-encrypted for sensitive keys
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
