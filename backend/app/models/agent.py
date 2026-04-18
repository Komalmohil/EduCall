"""Human agent data models for escalation handling."""

import enum
from datetime import datetime
from uuid import uuid4

from sqlalchemy import Column, String, Text, DateTime, Integer, Enum, JSON, ForeignKey, Boolean, Table, Float
from sqlalchemy.orm import relationship

from app.db.database import Base
from app.utils.datetime_iso import iso_utc


class AgentRole(str, enum.Enum):
    """Agent role for permissions."""
    AGENT = "agent"
    SUPERVISOR = "supervisor"
    ADMIN = "admin"


class EscalationMode(str, enum.Enum):
    """Mode for assigning escalated conversations to agents."""
    ROUND_ROBIN = "round_robin"
    FIRST_AVAILABLE = "first_available"
    SPECIFIC_AGENT = "specific_agent"
    BROADCAST = "broadcast"  # Notify all agents


class ControlMode(str, enum.Enum):
    """Who is currently controlling the conversation."""
    AI = "ai"
    HUMAN = "human"
    HYBRID = "hybrid"  # Both can respond


# Many-to-many junction table for Bot <-> HumanAgent
bot_agents = Table(
    'bot_agents',
    Base.metadata,
    Column('bot_id', String(36), ForeignKey('bots.id'), primary_key=True),
    Column('agent_id', String(36), ForeignKey('human_agents.id'), primary_key=True),
    Column('is_primary', Boolean, default=False),  # Primary agent for voice calls
    Column('created_at', DateTime, default=datetime.utcnow)
)


class HumanAgent(Base):
    """Human agent model for handling escalated conversations."""

    __tablename__ = "human_agents"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    admin_id = Column(String(36), ForeignKey("admin_users.id"), nullable=True)  # Multi-tenant: owner admin

    # Basic info
    name = Column(String(255), nullable=False)
    email = Column(String(255), unique=True, nullable=False)
    phone_number = Column(String(50), nullable=True)  # For voice transfers
    
    # Role and permissions
    role = Column(String(20), default="agent")  # agent, supervisor, admin
    
    # Authentication (simple for now)
    password_hash = Column(String(255), nullable=True)
    
    # Status
    is_active = Column(Boolean, default=True)
    is_available = Column(Boolean, default=False)  # Currently online/available
    current_status = Column(String(50), default="offline")  # offline, available, busy, break
    
    # Stats
    total_conversations = Column(Integer, default=0)
    avg_response_time_seconds = Column(Integer, nullable=True)
    avg_quality_score = Column(Float, nullable=True)  # Average rating 1-5
    total_ratings = Column(Integer, default=0)
    
    # SLA tracking
    sla_breaches = Column(Integer, default=0)
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    last_active_at = Column(DateTime, nullable=True)
    
    # Relationships
    bots = relationship("Bot", secondary=bot_agents, back_populates="agents")
    sessions = relationship("AgentSession", back_populates="agent", lazy="dynamic")
    conversations = relationship("Conversation", back_populates="assigned_agent", lazy="dynamic")
    quality_ratings = relationship(
        "QualityRating",
        back_populates="agent",
        foreign_keys="QualityRating.agent_id",
        lazy="dynamic",
    )

    def __repr__(self):
        return f"<HumanAgent {self.name} ({self.email})>"

    def to_dict(self, include_bots=False):
        """Convert to dictionary."""
        data = {
            "id": str(self.id),
            "name": self.name,
            "email": self.email,
            "phone_number": self.phone_number,
            "role": self.role,
            "is_active": self.is_active,
            "is_available": self.is_available,
            "current_status": self.current_status,
            "total_conversations": self.total_conversations,
            "avg_response_time_seconds": self.avg_response_time_seconds,
            "avg_quality_score": self.avg_quality_score,
            "total_ratings": self.total_ratings,
            "sla_breaches": self.sla_breaches,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            "last_active_at": self.last_active_at.isoformat() if self.last_active_at else None,
        }
        
        if include_bots:
            data["bots"] = [{"id": b.id, "name": b.name} for b in self.bots]
        
        return data


class AgentSession(Base):
    """Track agent WebSocket sessions and online status."""

    __tablename__ = "agent_sessions"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    
    # Agent reference
    agent_id = Column(String(36), ForeignKey("human_agents.id"), nullable=False)
    
    # Session info
    session_id = Column(String(255), nullable=False)  # WebSocket session ID
    is_active = Column(Boolean, default=True)
    
    # Active conversations this agent is handling
    active_conversation_ids = Column(JSON, default=list)
    
    # Timestamps
    connected_at = Column(DateTime, default=datetime.utcnow)
    last_seen = Column(DateTime, default=datetime.utcnow)
    disconnected_at = Column(DateTime, nullable=True)
    
    # Relationship
    agent = relationship("HumanAgent", back_populates="sessions")

    def __repr__(self):
        return f"<AgentSession {self.agent_id} session={self.session_id[:8]}...>"

    def to_dict(self):
        """Convert to dictionary."""
        return {
            "id": str(self.id),
            "agent_id": str(self.agent_id),
            "session_id": self.session_id,
            "is_active": self.is_active,
            "active_conversation_ids": self.active_conversation_ids,
            "connected_at": self.connected_at.isoformat() if self.connected_at else None,
            "last_seen": self.last_seen.isoformat() if self.last_seen else None,
            "disconnected_at": self.disconnected_at.isoformat() if self.disconnected_at else None,
        }


class EscalationQueue(Base):
    """Queue for conversations waiting for human agent assignment."""

    __tablename__ = "escalation_queue"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    
    # Conversation reference
    conversation_id = Column(String(36), ForeignKey("conversations.id"), nullable=False, unique=True)
    
    # Bot reference (to find eligible agents)
    bot_id = Column(String(36), ForeignKey("bots.id"), nullable=True)
    
    # Queue info
    priority = Column(Integer, default=0)  # Higher = more urgent
    reason = Column(Text, nullable=True)  # Why escalated
    
    # Status
    status = Column(String(20), default="pending")  # pending, assigned, completed, expired
    assigned_agent_id = Column(String(36), ForeignKey("human_agents.id"), nullable=True)
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    assigned_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    
    # Relationships
    conversation = relationship("Conversation")
    bot = relationship("Bot")
    assigned_agent = relationship("HumanAgent")

    def __repr__(self):
        return f"<EscalationQueue conv={self.conversation_id} status={self.status}>"

    def to_dict(self, include_conversation=False):
        """Convert to dictionary."""
        data = {
            "id": str(self.id),
            "conversation_id": str(self.conversation_id),
            "bot_id": str(self.bot_id) if self.bot_id else None,
            "priority": self.priority,
            "reason": self.reason,
            "status": self.status,
            "assigned_agent_id": str(self.assigned_agent_id) if self.assigned_agent_id else None,
            "created_at": iso_utc(self.created_at),
            "assigned_at": iso_utc(self.assigned_at),
            "completed_at": iso_utc(self.completed_at),
        }
        
        if include_conversation and self.conversation:
            data["conversation"] = self.conversation.to_dict()
        
        return data


class CannedResponse(Base):
    """Pre-written responses for common questions."""

    __tablename__ = "canned_responses"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    
    # Scope
    bot_id = Column(String(36), ForeignKey("bots.id"), nullable=True)  # Null = global
    agent_id = Column(String(36), ForeignKey("human_agents.id"), nullable=True)  # Personal responses
    
    # Content
    title = Column(String(255), nullable=False)  # Short name/trigger
    shortcut = Column(String(50), nullable=True)  # e.g., "/greeting"
    content = Column(Text, nullable=False)
    category = Column(String(100), nullable=True)  # For organization
    
    # Usage stats
    use_count = Column(Integer, default=0)
    
    # Status
    is_active = Column(Boolean, default=True)
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    bot = relationship("Bot")
    agent = relationship("HumanAgent")

    def __repr__(self):
        return f"<CannedResponse {self.title}>"

    def to_dict(self):
        """Convert to dictionary."""
        return {
            "id": str(self.id),
            "bot_id": str(self.bot_id) if self.bot_id else None,
            "agent_id": str(self.agent_id) if self.agent_id else None,
            "title": self.title,
            "shortcut": self.shortcut,
            "content": self.content,
            "category": self.category,
            "use_count": self.use_count,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class QualityRating(Base):
    """Quality score for agent conversations."""

    __tablename__ = "quality_ratings"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    
    # References
    conversation_id = Column(String(36), ForeignKey("conversations.id"), nullable=False)
    agent_id = Column(String(36), ForeignKey("human_agents.id"), nullable=False)
    rated_by_id = Column(String(36), ForeignKey("human_agents.id"), nullable=True)  # Supervisor who rated
    
    # Rating
    score = Column(Integer, nullable=False)  # 1-5
    
    # Detailed scores (optional)
    professionalism_score = Column(Integer, nullable=True)  # 1-5
    resolution_score = Column(Integer, nullable=True)  # 1-5
    response_quality_score = Column(Integer, nullable=True)  # 1-5
    
    # Feedback
    feedback = Column(Text, nullable=True)
    tags = Column(JSON, default=list)  # e.g., ["needs_improvement", "excellent_resolution"]
    
    # Source
    rated_by_customer = Column(Boolean, default=False)  # Customer or supervisor rating
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationships
    conversation = relationship("Conversation")
    agent = relationship("HumanAgent", foreign_keys=[agent_id], back_populates="quality_ratings")
    rated_by = relationship("HumanAgent", foreign_keys=[rated_by_id])

    def __repr__(self):
        return f"<QualityRating agent={self.agent_id} score={self.score}>"

    def to_dict(self):
        """Convert to dictionary."""
        return {
            "id": str(self.id),
            "conversation_id": str(self.conversation_id),
            "agent_id": str(self.agent_id),
            "rated_by_id": str(self.rated_by_id) if self.rated_by_id else None,
            "score": self.score,
            "professionalism_score": self.professionalism_score,
            "resolution_score": self.resolution_score,
            "response_quality_score": self.response_quality_score,
            "feedback": self.feedback,
            "tags": self.tags,
            "rated_by_customer": self.rated_by_customer,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class SLAConfig(Base):
    """SLA configuration for response time monitoring."""

    __tablename__ = "sla_configs"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    
    # Scope
    bot_id = Column(String(36), ForeignKey("bots.id"), nullable=True)  # Null = global default
    
    # SLA thresholds (in seconds)
    first_response_threshold = Column(Integer, default=60)  # Time to first response
    resolution_threshold = Column(Integer, default=1800)  # Time to resolution (30 min)
    message_response_threshold = Column(Integer, default=120)  # Time between messages
    
    # Priority-based thresholds (overrides if set)
    high_priority_first_response = Column(Integer, default=30)
    high_priority_resolution = Column(Integer, default=900)
    
    # Alerts
    alert_at_percentage = Column(Integer, default=80)  # Alert when 80% of threshold reached
    
    # Status
    is_active = Column(Boolean, default=True)
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationship
    bot = relationship("Bot")

    def __repr__(self):
        return f"<SLAConfig bot={self.bot_id}>"

    def to_dict(self):
        """Convert to dictionary."""
        return {
            "id": str(self.id),
            "bot_id": str(self.bot_id) if self.bot_id else None,
            "first_response_threshold": self.first_response_threshold,
            "resolution_threshold": self.resolution_threshold,
            "message_response_threshold": self.message_response_threshold,
            "high_priority_first_response": self.high_priority_first_response,
            "high_priority_resolution": self.high_priority_resolution,
            "alert_at_percentage": self.alert_at_percentage,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class SLAEvent(Base):
    """Track SLA events (breaches, warnings)."""

    __tablename__ = "sla_events"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    
    # References
    conversation_id = Column(String(36), ForeignKey("conversations.id"), nullable=False)
    agent_id = Column(String(36), ForeignKey("human_agents.id"), nullable=True)
    
    # Event type
    event_type = Column(String(50), nullable=False)  # warning, breach, resolved
    sla_type = Column(String(50), nullable=False)  # first_response, resolution, message_response
    
    # Details
    threshold_seconds = Column(Integer, nullable=False)
    actual_seconds = Column(Integer, nullable=True)
    
    # Status
    acknowledged = Column(Boolean, default=False)
    acknowledged_by_id = Column(String(36), ForeignKey("human_agents.id"), nullable=True)
    acknowledged_at = Column(DateTime, nullable=True)
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationships
    conversation = relationship("Conversation")
    agent = relationship("HumanAgent", foreign_keys=[agent_id])
    acknowledged_by = relationship("HumanAgent", foreign_keys=[acknowledged_by_id])

    def __repr__(self):
        return f"<SLAEvent {self.event_type} {self.sla_type}>"

    def to_dict(self):
        """Convert to dictionary."""
        return {
            "id": str(self.id),
            "conversation_id": str(self.conversation_id),
            "agent_id": str(self.agent_id) if self.agent_id else None,
            "event_type": self.event_type,
            "sla_type": self.sla_type,
            "threshold_seconds": self.threshold_seconds,
            "actual_seconds": self.actual_seconds,
            "acknowledged": self.acknowledged,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class WhisperMessage(Base):
    """Private messages from supervisor to agent (not visible to customer)."""

    __tablename__ = "whisper_messages"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    
    # References
    conversation_id = Column(String(36), ForeignKey("conversations.id"), nullable=False)
    from_agent_id = Column(String(36), ForeignKey("human_agents.id"), nullable=False)  # Supervisor
    to_agent_id = Column(String(36), ForeignKey("human_agents.id"), nullable=False)  # Agent
    
    # Content
    content = Column(Text, nullable=False)
    
    # Status
    is_read = Column(Boolean, default=False)
    read_at = Column(DateTime, nullable=True)
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationships
    conversation = relationship("Conversation")
    from_agent = relationship("HumanAgent", foreign_keys=[from_agent_id])
    to_agent = relationship("HumanAgent", foreign_keys=[to_agent_id])

    def __repr__(self):
        return f"<WhisperMessage from={self.from_agent_id} to={self.to_agent_id}>"

    def to_dict(self):
        """Convert to dictionary."""
        return {
            "id": str(self.id),
            "conversation_id": str(self.conversation_id),
            "from_agent_id": str(self.from_agent_id),
            "to_agent_id": str(self.to_agent_id),
            "content": self.content,
            "is_read": self.is_read,
            "read_at": self.read_at.isoformat() if self.read_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class AgentTransfer(Base):
    """Track transfers between agents."""

    __tablename__ = "agent_transfers"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    
    # References
    conversation_id = Column(String(36), ForeignKey("conversations.id"), nullable=False)
    from_agent_id = Column(String(36), ForeignKey("human_agents.id"), nullable=False)
    to_agent_id = Column(String(36), ForeignKey("human_agents.id"), nullable=False)
    
    # Transfer details
    reason = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)  # Internal notes for receiving agent
    
    # Status
    status = Column(String(20), default="pending")  # pending, accepted, declined, completed
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    accepted_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    
    # Relationships
    conversation = relationship("Conversation")
    from_agent = relationship("HumanAgent", foreign_keys=[from_agent_id])
    to_agent = relationship("HumanAgent", foreign_keys=[to_agent_id])

    def __repr__(self):
        return f"<AgentTransfer from={self.from_agent_id} to={self.to_agent_id}>"

    def to_dict(self):
        """Convert to dictionary."""
        return {
            "id": str(self.id),
            "conversation_id": str(self.conversation_id),
            "from_agent_id": str(self.from_agent_id),
            "to_agent_id": str(self.to_agent_id),
            "reason": self.reason,
            "notes": self.notes,
            "status": self.status,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "accepted_at": self.accepted_at.isoformat() if self.accepted_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
        }
