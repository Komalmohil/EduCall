"""Lead qualifying criteria model – defines which criteria to track per lead type."""

from datetime import datetime
from uuid import uuid4

from sqlalchemy import Column, String, DateTime, Integer, Boolean, JSON, ForeignKey

from app.db.database import Base


class LeadQualifyingCriterion(Base):
    """Definition of a single lead qualifying criterion (e.g. email, message, country, solutions)."""

    __tablename__ = "lead_qualifying_criteria"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    admin_id = Column(String(36), ForeignKey("admin_users.id"), nullable=True)  # Multi-tenant: owner admin
    key = Column(String(64), nullable=False)  # slug e.g. email, message, country, solutions
    label = Column(String(255), nullable=False)
    field_type = Column(String(32), nullable=False)  # text, select, multiselect, email, etc.
    options = Column(JSON, nullable=True)  # for select/multiselect: list of option strings
    required = Column(Boolean, default=False)
    sort_order = Column(Integer, default=0)
    active = Column(Boolean, default=True)
    # Rule: exclude = disqualify if value in options; include = disqualify if not in options; required = must be present
    rule_type = Column(String(32), default="include", nullable=False)  # "exclude" | "include" | "required"
    # Which lead attribute to read: "country", "qa:email_type", etc.
    lead_field = Column(String(128), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def __repr__(self):
        return f"<LeadQualifyingCriterion {self.key}>"

    def to_dict(self):
        return {
            "id": str(self.id),
            "admin_id": self.admin_id,
            "key": self.key,
            "label": self.label,
            "field_type": self.field_type,
            "options": self.options,
            "required": self.required,
            "sort_order": self.sort_order,
            "active": self.active,
            "rule_type": self.rule_type or "include",
            "lead_field": self.lead_field,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
