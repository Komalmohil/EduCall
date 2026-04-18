"""WebhookIntegration model — stores inbound lead webhook configurations."""

from datetime import datetime
from uuid import uuid4

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, JSON, String, Text

from app.db.database import Base


class WebhookIntegration(Base):
    """
    One row per webhook source (e.g. HubSpot form, Typeform, Webflow).

    The public endpoint is:
        POST /api/webhooks/lead/{token}

    `field_mappings` maps the *sender's* field name to our canonical field:
        {"Email Address": "email", "Mobile": "phone", "Given Name": "first_name"}

    Supported target fields: first_name, last_name, name, email, phone,
                             company, country, notes, utm_source, utm_medium, utm_campaign, page_url
    """

    __tablename__ = "webhook_integrations"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    admin_id = Column(String(36), ForeignKey("admin_users.id"), nullable=True)

    name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)

    # Secret token embedded in the webhook URL — never changes unless regenerated
    token = Column(String(64), unique=True, nullable=False, index=True)

    # Custom field mappings: {their_field_name: our_field_name}
    field_mappings = Column(JSON, default=dict)

    is_active = Column(Boolean, default=True, nullable=False)

    # Stats — updated on every received payload
    last_received_at = Column(DateTime, nullable=True)
    total_received = Column(Integer, default=0, nullable=False)

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self, include_token: bool = True) -> dict:
        d = {
            "id": str(self.id),
            "admin_id": str(self.admin_id) if self.admin_id else None,
            "name": self.name,
            "description": self.description,
            "field_mappings": self.field_mappings or {},
            "is_active": self.is_active,
            "last_received_at": self.last_received_at.isoformat() if self.last_received_at else None,
            "total_received": self.total_received or 0,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
        if include_token:
            d["token"] = self.token
        return d
