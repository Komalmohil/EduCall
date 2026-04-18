"""Conversation and message data models."""

import enum
from datetime import datetime
from typing import Optional, List
from uuid import uuid4

from sqlalchemy import Column, String, Text, DateTime, Integer, Enum, JSON, ForeignKey, Boolean
from sqlalchemy.orm import relationship

from app.db.database import Base
from app.utils.datetime_iso import iso_utc


class ConversationChannel(str, enum.Enum):
    """Conversation channel enum."""
    CHAT = "chat"
    VOICE_WEB = "voice_web"
    VOICE_PHONE = "voice_phone"
    OUTBOUND = "outbound"


class ConversationState(str, enum.Enum):
    """Conversation state enum."""
    GREETING = "greeting"
    ANSWERING = "answering"
    QUALIFYING = "qualifying"
    BOOKING = "booking"
    CONFIRMED = "confirmed"
    ESCALATING = "escalating"
    LISTENING = "listening"
    ENDED = "ended"


class Conversation(Base):
    """Conversation model for tracking chat/call sessions."""

    __tablename__ = "conversations"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    admin_id = Column(String(36), ForeignKey("admin_users.id"), nullable=True)  # Multi-tenant: owner admin

    # Session identifier for WebSocket/LiveKit
    session_id = Column(String(255), unique=True, nullable=False)
    
    # Channel
    channel = Column(Enum(ConversationChannel), default=ConversationChannel.CHAT)
    
    # Bot reference (optional for legacy conversations)
    bot_id = Column(String(36), ForeignKey("bots.id"), nullable=True)
    
    # Lead reference (optional - might start anonymous)
    lead_id = Column(String(36), ForeignKey("leads.id"), nullable=True)
    
    # State machine
    state = Column(Enum(ConversationState), default=ConversationState.GREETING)
    
    # Context
    page_url = Column(Text, nullable=True)
    user_agent = Column(Text, nullable=True)
    
    # Call-specific fields
    call_sid = Column(String(255), nullable=True)  # Twilio/LiveKit call ID
    caller_phone = Column(String(50), nullable=True)  # Inbound caller number (Twilio From)
    call_duration = Column(Integer, nullable=True)  # seconds
    call_recording_url = Column(Text, nullable=True)
    
    # Transcript & Summary
    transcript = Column(Text, nullable=True)  # Full transcript
    summary = Column(JSON, nullable=True)  # Structured summary
    
    # Escalation
    escalated = Column(Boolean, default=False)
    escalated_at = Column(DateTime, nullable=True)
    escalation_reason = Column(String(255), nullable=True)
    
    # Human agent control
    assigned_agent_id = Column(String(36), ForeignKey("human_agents.id"), nullable=True)
    control_mode = Column(String(20), default="ai")  # ai, human, hybrid
    agent_joined_at = Column(DateTime, nullable=True)
    agent_left_at = Column(DateTime, nullable=True)
    agent_messages_count = Column(Integer, default=0)
    
    # Qualification tracking
    qualification_step = Column(Integer, default=0)
    qualification_data = Column(JSON, default=dict)
    
    # Timestamps
    started_at = Column(DateTime, default=datetime.utcnow)
    ended_at = Column(DateTime, nullable=True)
    
    # Relationships
    messages = relationship("Message", back_populates="conversation", lazy="dynamic")
    recordings = relationship("CallRecording", back_populates="conversation", lazy="dynamic")
    bot = relationship("Bot", back_populates="conversations")
    assigned_agent = relationship("HumanAgent", back_populates="conversations")

    def __repr__(self):
        return f"<Conversation {self.session_id} ({self.channel.value})>"

    def to_dict(self, include_messages=False):
        """Convert to dictionary."""
        data = {
            "id": str(self.id),
            "session_id": self.session_id,
            "channel": self.channel.value if self.channel else None,
            "bot_id": str(self.bot_id) if self.bot_id else None,
            "lead_id": str(self.lead_id) if self.lead_id else None,
            "state": self.state.value if self.state else None,
            "page_url": self.page_url,
            "call_sid": self.call_sid,
            "call_duration": self.call_duration,
            "call_recording_url": self.call_recording_url,
            "transcript": self.transcript,
            "summary": self.summary,
            "escalated": self.escalated,
            "escalation_reason": self.escalation_reason,
            "assigned_agent_id": str(self.assigned_agent_id) if self.assigned_agent_id else None,
            "control_mode": self.control_mode,
            "agent_joined_at": iso_utc(self.agent_joined_at),
            "agent_messages_count": self.agent_messages_count,
            "qualification_data": self.qualification_data,
            "started_at": iso_utc(self.started_at),
            "ended_at": iso_utc(self.ended_at),
        }
        
        if include_messages:
            data["messages"] = [m.to_dict() for m in self.messages.order_by(Message.created_at)]
        
        return data


def conversation_still_open_clause():
    """
    SQLAlchemy filter: conversation is still open for agent dashboards and stats.
    Treat as closed if ended_at is set OR state is ENDED (some code paths set state without ended_at).
    """
    from sqlalchemy import and_

    return and_(
        Conversation.ended_at.is_(None),
        Conversation.state != ConversationState.ENDED,
    )


class Message(Base):
    """Message model for storing individual chat/voice turns."""

    __tablename__ = "messages"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    
    # Conversation reference
    conversation_id = Column(String(36), ForeignKey("conversations.id"), nullable=False)
    
    # Message content
    role = Column(String(20), nullable=False)  # user, assistant, system, agent
    content = Column(Text, nullable=False)
    
    # Sender info (for agent messages)
    sender_agent_id = Column(String(36), ForeignKey("human_agents.id"), nullable=True)
    sender_name = Column(String(255), nullable=True)  # For display
    
    # Voice-specific
    audio_url = Column(Text, nullable=True)
    duration_ms = Column(Integer, nullable=True)
    
    # RAG context used
    sources = Column(JSON, nullable=True)  # List of source references
    
    # Tool calls
    tool_calls = Column(JSON, nullable=True)
    tool_results = Column(JSON, nullable=True)
    
    # Metadata
    tokens_used = Column(Integer, nullable=True)
    latency_ms = Column(Integer, nullable=True)
    
    # Timestamp
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationship
    conversation = relationship("Conversation", back_populates="messages")

    def __repr__(self):
        return f"<Message {self.role}: {self.content[:50]}...>"

    def to_dict(self):
        """Convert to dictionary."""
        return {
            "id": str(self.id),
            "conversation_id": str(self.conversation_id),
            "role": self.role,
            "content": self.content,
            "sender_agent_id": str(self.sender_agent_id) if self.sender_agent_id else None,
            "sender_name": self.sender_name,
            "sources": self.sources,
            "created_at": iso_utc(self.created_at),
        }
