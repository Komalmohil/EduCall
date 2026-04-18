"""Admin user model for multi-tenant admin/agent. Admins can signup and login; agents login only."""

from datetime import datetime
from uuid import uuid4

from sqlalchemy import Column, String, DateTime

from app.db.database import Base


class AdminUser(Base):
    """Admin user: can sign up and log in. Separate from HumanAgent (agents)."""

    __tablename__ = "admin_users"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    name = Column(String(255), nullable=False)
    email = Column(String(255), unique=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        return {
            "id": str(self.id),
            "name": self.name,
            "email": self.email,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
