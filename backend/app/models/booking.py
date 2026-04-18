"""Booking model: every appointment is stored here for conflict checks and a single source of truth."""

from datetime import datetime, date, time
from uuid import uuid4

from sqlalchemy import Column, String, Text, DateTime, Date, Time, Integer, ForeignKey

from app.db.database import Base


class Booking(Base):
    """
    One row per booked appointment (chat, voice, webhook, schedule API).
    Used to prevent double-booking and to suggest alternative times.
    """

    __tablename__ = "bookings"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    lead_id = Column(String(36), ForeignKey("leads.id"), nullable=True)
    admin_id = Column(String(36), ForeignKey("admin_users.id"), nullable=True)

    name = Column(String(255), nullable=False)
    email = Column(String(255), nullable=False)
    phone = Column(String(50), nullable=True)

    # Slot in UTC (naive) for consistent conflict checks
    booking_slot_start = Column(DateTime, nullable=False)
    # Date-only and time-only (some DBs have these as NOT NULL; we set them from booking_slot_start)
    scheduled_date = Column(Date, nullable=True)
    scheduled_time = Column(Time, nullable=True)
    duration_minutes = Column(Integer, default=60)

    source = Column(String(50), nullable=False)  # chat_booking, voice_browser, voice_phone, webhook, schedule_api
    status = Column(String(20), default="confirmed")  # confirmed, cancelled
    booking_link = Column(Text, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def __repr__(self):
        return f"<Booking {self.name} {self.booking_slot_start}>"
