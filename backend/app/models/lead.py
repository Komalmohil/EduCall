"""Lead data model."""

import enum
from datetime import datetime
from typing import Optional
from uuid import uuid4

from sqlalchemy import Column, String, Text, DateTime, Integer, Enum, JSON, ForeignKey

from app.db.database import Base


class LeadStatus(str, enum.Enum):
    """Lead status enum."""
    NEW = "new"
    CONTACTED = "contacted"
    QUALIFIED = "qualified"  # Legacy: no longer set; use is_qualified_lead + pipeline statuses
    BOOKED = "booked"
    CONVERTED = "converted"
    LOST = "lost"
    QUEUED = "queued"   # Scheduled for outbound call (waiting in queue)
    WAITING = "waiting" # Call not answered; waiting for retry
    CALLING = "calling" # Call placed, ringing / in progress


class Lead(Base):
    """Lead model for storing prospect information."""

    __tablename__ = "leads"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    admin_id = Column(String(36), ForeignKey("admin_users.id"), nullable=True)  # Multi-tenant: owner admin

    # Contact Information
    name = Column(String(255), nullable=False)
    email = Column(String(255), nullable=False)
    phone = Column(String(50), nullable=False)
    company = Column(String(255), nullable=True)
    country = Column(String(100), nullable=True)
    
    # Lead Source & Context
    source = Column(String(100), default="website")  # website, test_form, api
    page_url = Column(Text, nullable=True)
    utm_source = Column(String(100), nullable=True)
    utm_medium = Column(String(100), nullable=True)
    utm_campaign = Column(String(100), nullable=True)
    
    # Status & Scoring
    status = Column(Enum(LeadStatus), default=LeadStatus.NEW)
    score = Column(Integer, default=0)
    
    # Qualification Data
    qualification_answers = Column(JSON, default=dict)
    # Expected fields: project_type, timeline, budget_range, decision_maker, 
    #                  team_size, tech_stack, urgency, services_needed, description
    
    # Call Tracking
    call_attempts = Column(Integer, default=0)
    last_call_at = Column(DateTime, nullable=True)
    next_call_at = Column(DateTime, nullable=True)
    preferred_contact_time = Column(String(100), nullable=True)
    timezone = Column(String(50), nullable=True)
    
    # Booking
    booking_status = Column(String(50), nullable=True)
    booking_link = Column(Text, nullable=True)
    booked_at = Column(DateTime, nullable=True)
    # Appointment slot (when the meeting is scheduled); used for calendar view
    booking_slot_start = Column(DateTime, nullable=True)
    
    # Notes & Summary
    notes = Column(Text, nullable=True)
    ai_summary = Column(Text, nullable=True)
    
    # Flags
    is_test = Column(String(10), default="false")  # "true" for test leads
    escalated = Column(String(10), default="false")
    # Qualification result: "Yes" | "No" | null (blank = not yet evaluated)
    is_qualified_lead = Column(String(10), nullable=True, default=None)
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def __repr__(self):
        return f"<Lead {self.name} ({self.email})>"

    def to_dict(self):
        """Convert to dictionary. Safe for JSON/API (no None for required response fields)."""
        return {
            "id": str(self.id),
            "name": self.name,
            "email": self.email,
            "phone": self.phone,
            "company": self.company,
            "country": self.country,
            "source": self.source or "website",
            "status": (self.status.value if self.status else "new"),
            "score": self.score if self.score is not None else 0,
            "qualification_answers": self.qualification_answers if self.qualification_answers is not None else {},
            "call_attempts": self.call_attempts if self.call_attempts is not None else 0,
            "booking_status": self.booking_status,
            "booking_link": self.booking_link,
            "booked_at": self.booked_at.isoformat() if self.booked_at else None,
            "booking_slot_start": self.booking_slot_start.isoformat() if self.booking_slot_start else None,
            "notes": self.notes,
            "is_test": self.is_test if self.is_test is not None else "false",
            "is_qualified_lead": self.is_qualified_lead,
            "created_at": self.created_at.isoformat() if self.created_at else "",
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
