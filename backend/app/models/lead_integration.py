"""Lead integration data model for storing custom fields from webhooks."""

from datetime import datetime
from uuid import uuid4

from sqlalchemy import Column, String, Text, DateTime, ForeignKey

from app.db.database import Base


class LeadIntegration(Base):
    """LeadIntegration model for storing custom/extra fields as key-value pairs."""

    __tablename__ = "lead_integrations"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    lead_id = Column(String(36), ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True)
    webhook_integration_id = Column(String(36), ForeignKey("webhook_integrations.id"), nullable=True, index=True)
    
    # Custom fields stored as JSON for flexibility
    # Example: { "project_type": "Web Application", "budget_range": "$50k - $100k", ... }
    custom_fields = Column(Text, nullable=False)  # JSON string
    
    # Metadata
    raw_payload = Column(Text, nullable=True)  # Original JSON payload received
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        """Convert to dictionary."""
        import json
        return {
            'id': self.id,
            'lead_id': self.lead_id,
            'webhook_integration_id': self.webhook_integration_id,
            'custom_fields': json.loads(self.custom_fields) if self.custom_fields else {},
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }
