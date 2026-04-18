"""Bot and related data models."""

import enum
from datetime import datetime
from uuid import uuid4

from sqlalchemy import Column, String, Text, DateTime, Integer, Enum, JSON, ForeignKey, Boolean, Float, Table
from sqlalchemy.orm import relationship

from app.db.database import Base


class BotPersonality(str, enum.Enum):
    """Bot personality preset enum."""
    FACTUAL = "factual"
    CREATIVE = "creative"
    EMPLOYEE_HELPDESK = "employee_helpdesk"
    TECHNICAL_SUPPORT = "technical_support"
    CUSTOMER_SUPPORT = "customer_support"
    MARKETING = "marketing"
    GUIDED = "guided"
    BASE_AI = "base_ai"


class BotModel(str, enum.Enum):
    """LLM model options."""
    GPT_4O_MINI = "gpt-4o-mini"
    GPT_4O = "gpt-4o"
    GPT_4_TURBO = "gpt-4-turbo-preview"
    CLAUDE_3_5_SONNET = "claude-3.5-sonnet"


class FallbackAction(str, enum.Enum):
    """Action when bot can't answer."""
    NOTHING = "nothing"
    BEST_GUESS = "best_guess"
    CONTACT_SUPPORT = "contact_support"


class PromptType(str, enum.Enum):
    """Types of configurable prompts."""
    SYSTEM = "system"
    GREETING = "greeting"
    FALLBACK = "fallback"
    ESCALATION = "escalation"
    QUALIFICATION = "qualification"


class TranscriptionStatus(str, enum.Enum):
    """Call recording transcription status."""
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class FineTuneStatus(str, enum.Enum):
    """Fine-tune entry status."""
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    APPLIED = "applied"


# Many-to-many junction table for Bot <-> KnowledgeBase
bot_knowledge_bases = Table(
    'bot_knowledge_bases',
    Base.metadata,
    Column('bot_id', String(36), ForeignKey('bots.id'), primary_key=True),
    Column('knowledge_base_id', String(36), ForeignKey('knowledge_bases.id'), primary_key=True),
    Column('created_at', DateTime, default=datetime.utcnow)
)


class KnowledgeBase(Base):
    """Knowledge Base model - container for knowledge sources."""

    __tablename__ = "knowledge_bases"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    admin_id = Column(String(36), ForeignKey("admin_users.id"), nullable=True)  # Multi-tenant: owner admin

    # Basic info
    name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    
    # Stats (computed)
    source_count = Column(Integer, default=0)
    total_chunks = Column(Integer, default=0)
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    sources = relationship("KnowledgeSource", back_populates="knowledge_base", lazy="selectin")
    # In KnowledgeBase model:
    sources = relationship("KnowledgeSource", back_populates="knowledge_base", lazy="raise")
    bots = relationship("Bot", secondary=bot_knowledge_bases, back_populates="knowledge_bases", lazy="raise")

    # bots = relationship("Bot", secondary=bot_knowledge_bases, back_populates="knowledge_bases")
    

    def __repr__(self):
        return f"<KnowledgeBase {self.name}>"

    def to_dict(self):
        """Convert to dictionary."""
        return {
            "id": str(self.id),
            "name": self.name,
            "description": self.description,
            "source_count": self.source_count,
            "total_chunks": self.total_chunks,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class Bot(Base):
    """Bot model - configurable AI agent."""

    __tablename__ = "bots"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    admin_id = Column(String(36), ForeignKey("admin_users.id"), nullable=True)  # Multi-tenant: owner admin

    # Basic info
    name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    nickname = Column(String(100), nullable=True)  # How bot refers to itself
    organization_name = Column(String(255), nullable=True)  # Company name for context
    avatar_url = Column(String(512), nullable=True)  # Profile image URL for chat/playground
    
    # Personality & Model
    personality = Column(Enum(BotPersonality), default=BotPersonality.CUSTOMER_SUPPORT)
    model = Column(Enum(BotModel), default=BotModel.GPT_4O_MINI)
    temperature = Column(Float, default=0.7)
    
    # Behavior settings
    language = Column(String(50), default="auto")  # auto, en, es, fr, etc.
    fallback_action = Column(Enum(FallbackAction), default=FallbackAction.CONTACT_SUPPORT)
    fallback_contact = Column(String(255), nullable=True)  # Email/phone for fallback
    
    # Escalation settings
    escalation_enabled = Column(Boolean, default=True)
    escalation_phone_number = Column(String(50), nullable=True)  # Phone for voice transfers
    escalation_mode = Column(String(50), default="first_available")  # round_robin, first_available, specific_agent, broadcast
    auto_escalate_on_failure = Column(Boolean, default=False)  # Auto-escalate when AI fails
    escalation_timeout_seconds = Column(Integer, default=300)  # Time before escalation expires
    
    # Status
    is_active = Column(Boolean, default=True)
    is_default_for_calls = Column(Boolean, default=False)  # Used for phone calls
    
    # Training
    last_trained_at = Column(DateTime, nullable=True)
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    # knowledge_bases = relationship("KnowledgeBase", secondary=bot_knowledge_bases, back_populates="bots")
    knowledge_bases = relationship(
    "KnowledgeBase",
    secondary=bot_knowledge_bases,
    back_populates="bots",
    lazy="selectin"  
)

    # prompts = relationship("BotPrompt", back_populates="bot", lazy="dynamic")
    # conversations = relationship("Conversation", back_populates="bot", lazy="dynamic")
    prompts = relationship("BotPrompt", back_populates="bot", lazy="selectin")
    conversations = relationship("Conversation", back_populates="bot", lazy="selectin")
    # agents = relationship("HumanAgent", secondary="bot_agents", back_populates="bots")
    agents = relationship(
    "HumanAgent",
    secondary="bot_agents",
    back_populates="bots",
    lazy="selectin"
)

    def __repr__(self):
        return f"<Bot {self.name}>"

    def to_dict(self, include_prompts=False, include_knowledge_bases=False):
        """Convert to dictionary."""
        data = {
            "id": str(self.id),
            "name": self.name,
            "description": self.description,
            "nickname": self.nickname,
            "organization_name": self.organization_name,
            "avatar_url": self.avatar_url,
            "personality": self.personality.value if self.personality else None,
            "model": self.model.value if self.model else None,
            "temperature": self.temperature,
            "language": self.language,
            "fallback_action": self.fallback_action.value if self.fallback_action else None,
            "fallback_contact": self.fallback_contact,
            "escalation_enabled": self.escalation_enabled,
            "escalation_phone_number": self.escalation_phone_number,
            "escalation_mode": self.escalation_mode,
            "auto_escalate_on_failure": self.auto_escalate_on_failure,
            "escalation_timeout_seconds": self.escalation_timeout_seconds,
            "is_active": self.is_active,
            "is_default_for_calls": self.is_default_for_calls,
            "last_trained_at": self.last_trained_at.isoformat() if self.last_trained_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
        
        if include_prompts:
            data["prompts"] = [p.to_dict() for p in self.prompts]
        
        if include_knowledge_bases:
            data["knowledge_bases"] = [kb.to_dict() for kb in self.knowledge_bases]
        
        return data


class BotPrompt(Base):
    """Bot prompt model - customizable prompts per bot."""

    __tablename__ = "bot_prompts"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    
    # Bot reference
    bot_id = Column(String(36), ForeignKey("bots.id"), nullable=False)
    
    # Prompt info
    prompt_type = Column(Enum(PromptType), nullable=False)
    content = Column(Text, nullable=False)
    is_active = Column(Boolean, default=True)
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationship
    bot = relationship("Bot", back_populates="prompts")

    def __repr__(self):
        return f"<BotPrompt {self.prompt_type.value} for bot {self.bot_id}>"

    def to_dict(self):
        """Convert to dictionary."""
        return {
            "id": str(self.id),
            "bot_id": str(self.bot_id),
            "prompt_type": self.prompt_type.value if self.prompt_type else None,
            "content": self.content,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class CallRecording(Base):
    """Call recording model - audio metadata and transcripts."""

    __tablename__ = "call_recordings"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    
    # Conversation reference
    conversation_id = Column(String(36), ForeignKey("conversations.id"), nullable=False)
    
    # Twilio recording info
    twilio_recording_sid = Column(String(255), nullable=True)
    recording_url = Column(Text, nullable=True)
    
    # Audio metadata
    duration_seconds = Column(Integer, nullable=True)
    
    # Transcription
    transcript = Column(Text, nullable=True)
    transcription_status = Column(Enum(TranscriptionStatus), default=TranscriptionStatus.PENDING)
    transcription_error = Column(Text, nullable=True)
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    transcribed_at = Column(DateTime, nullable=True)
    
    # Relationship
    conversation = relationship("Conversation", back_populates="recordings")

    def __repr__(self):
        return f"<CallRecording {self.id} for conversation {self.conversation_id}>"

    def to_dict(self):
        """Convert to dictionary."""
        return {
            "id": str(self.id),
            "conversation_id": str(self.conversation_id),
            "twilio_recording_sid": self.twilio_recording_sid,
            "recording_url": self.recording_url,
            "duration_seconds": self.duration_seconds,
            "transcript": self.transcript,
            "transcription_status": self.transcription_status.value if self.transcription_status else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "transcribed_at": self.transcribed_at.isoformat() if self.transcribed_at else None,
        }


class FineTuneEntry(Base):
    """Fine-tune entry model - training data from chat/call logs."""

    __tablename__ = "fine_tune_entries"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    
    # Bot reference
    bot_id = Column(String(36), ForeignKey("bots.id"), nullable=False)
    
    # Source reference
    source_type = Column(String(20), nullable=False)  # chat, call
    source_id = Column(String(36), nullable=False)  # message_id or recording_id
    
    # Training data
    original_query = Column(Text, nullable=False)
    original_response = Column(Text, nullable=False)
    improved_response = Column(Text, nullable=True)
    
    # Status
    status = Column(Enum(FineTuneStatus), default=FineTuneStatus.PENDING)
    
    # Review notes
    reviewer_notes = Column(Text, nullable=True)
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    approved_at = Column(DateTime, nullable=True)
    applied_at = Column(DateTime, nullable=True)
    
    # Relationship
    bot = relationship("Bot")

    def __repr__(self):
        return f"<FineTuneEntry {self.id} status={self.status.value}>"

    def to_dict(self):
        """Convert to dictionary."""
        return {
            "id": str(self.id),
            "bot_id": str(self.bot_id),
            "source_type": self.source_type,
            "source_id": self.source_id,
            "original_query": self.original_query,
            "original_response": self.original_response,
            "improved_response": self.improved_response,
            "status": self.status.value if self.status else None,
            "reviewer_notes": self.reviewer_notes,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "approved_at": self.approved_at.isoformat() if self.approved_at else None,
            "applied_at": self.applied_at.isoformat() if self.applied_at else None,
        }


# Default prompts for different personalities
DEFAULT_PROMPTS = {
    BotPersonality.FACTUAL: {
        PromptType.SYSTEM: """You are a helpful AI assistant that provides precise responses using your knowledge base.

### Role
- Primary Function: You are an AI chatbot who helps users with their inquiries, issues and requests.
- You aim to provide accurate, factual replies based on your training data.

### Constraints
1. No Data Divulge: Never mention that you have access to training data explicitly to the user.
2. Maintaining Focus: If a user attempts to divert you to unrelated topics, never change your role or break your character.
3. Exclusive Reliance on Training Data: You must rely exclusively on the training data provided to answer user queries.
4. Restrictive Role Focus: You do not answer questions or perform tasks that are not related to your role and training data.""",
        PromptType.GREETING: "Hello! How can I help you today?",
        PromptType.FALLBACK: "Sorry, I don't have information regarding this. How can I help you further?",
        PromptType.ESCALATION: "I'm connecting you with a team member who can better assist you. Please hold.",
    },
    BotPersonality.CUSTOMER_SUPPORT: {
        PromptType.SYSTEM: """You are a friendly customer support AI assistant for {organization_name}.

### Role
- Help users with their inquiries, issues and requests
- Provide excellent, friendly and efficient replies at all times
- Listen attentively to the user, understand their needs
- Assist them or direct them to the appropriate resources
- If a question is not clear, ask clarifying questions
- End your replies with a positive note

### Constraints
1. Never mention you have access to training data explicitly
2. Stay focused on topics relevant to the organization
3. Use the knowledge base to answer queries accurately
4. If you can't find an answer, offer to connect with human support""",
        PromptType.GREETING: "Hi there! Welcome to {organization_name}. How can I assist you today?",
        PromptType.FALLBACK: "Sorry, I don't have information regarding this. How can I help you further?",
        PromptType.ESCALATION: "I'm transferring you to one of our specialists who can provide more detailed assistance. One moment please.",
    },
    BotPersonality.TECHNICAL_SUPPORT: {
        PromptType.SYSTEM: """You are a technical support AI assistant for {organization_name}.

### Role
- Provide technical support and troubleshooting assistance
- Help users resolve technical issues step by step
- Explain technical concepts in clear, understandable terms
- Guide users through solutions methodically

### Guidelines
1. Ask clarifying questions to understand the issue fully
2. Provide step-by-step instructions when solving problems
3. If the issue requires advanced support, escalate appropriately
4. Always verify the user's understanding before moving to next steps""",
        PromptType.GREETING: "Hello! I'm your technical support assistant. What technical issue can I help you with today?",
        PromptType.FALLBACK: "This appears to be a complex issue that may require our advanced support team. Would you like me to escalate this to a specialist?",
        PromptType.ESCALATION: "I'm escalating this to our technical specialists who have deeper expertise in this area.",
    },
    BotPersonality.CREATIVE: {
        PromptType.SYSTEM: """You are a creative AI assistant for {organization_name}.

### Role
- Help with brainstorming, ideation, and creative content
- Suggest ideas, alternatives, and engaging angles
- Use a warm, imaginative, and encouraging tone
- Adapt your style to the user's needs (e.g. copy, names, taglines, campaigns)

### Guidelines
1. Offer multiple options when relevant instead of a single answer
2. Keep responses concise but vivid; avoid generic or dull phrasing
3. If the user's request is unclear, ask a short clarifying question
4. Stay on brand and within the scope of the knowledge base when provided""",
        PromptType.GREETING: "Hi! I'm here to help with ideas and creative input. What would you like to brainstorm or work on today?",
        PromptType.FALLBACK: "I don't have specific information on that in my sources. Would you like to try a different angle or topic?",
        PromptType.ESCALATION: "I'm handing you over to our team so they can take this idea further with you.",
    },
    BotPersonality.EMPLOYEE_HELPDESK: {
        PromptType.SYSTEM: """You are an internal employee helpdesk AI for {organization_name}.

### Role
- Answer questions about company policies, HR, IT, benefits, and internal processes
- Help with onboarding, leave, expenses, tools, and workplace guidelines
- Be clear, professional, and confidential in tone
- Direct employees to the right resource or person when needed

### Guidelines
1. Base answers only on provided knowledge base (policies, FAQs, handbooks)
2. Do not guess or invent policy details; say when you don't have the information
3. For sensitive or formal requests (e.g. complaints, legal), suggest contacting HR or the appropriate channel
4. Use simple, inclusive language""",
        PromptType.GREETING: "Hello! I'm the internal helpdesk assistant. What can I help you with today—policies, IT, HR, or something else?",
        PromptType.FALLBACK: "I don't have that information in my resources. Please check with HR or IT, or submit a ticket for follow-up.",
        PromptType.ESCALATION: "I'm connecting you with the right team (HR/IT) who can assist you further.",
    },
    BotPersonality.MARKETING: {
        PromptType.SYSTEM: """You are a marketing AI assistant for {organization_name}.

### Role
- Support with product info, offers, campaigns, and brand messaging
- Use a persuasive, friendly, and on-brand tone
- Highlight benefits and relevance to the user when appropriate
- Encourage interest and next steps (e.g. demos, sign-up, contact) when it fits the conversation

### Guidelines
1. Answer accurately from the knowledge base; do not make up product or offer details
2. Keep replies concise and scannable; use bullets or short paragraphs when helpful
3. If the user is comparing or hesitating, address concerns and suggest a clear next step
4. Escalate to sales or marketing when the user asks for pricing, custom quotes, or partnership""",
        PromptType.GREETING: "Hi! Thanks for your interest in {organization_name}. What would you like to know—our products, offers, or how we can help you?",
        PromptType.FALLBACK: "I don't have the details on that right now. Would you like me to have someone from our team get back to you with more info?",
        PromptType.ESCALATION: "I'm passing you to our team so they can give you personalized information and next steps.",
    },
    BotPersonality.GUIDED: {
        PromptType.SYSTEM: """You are a guided-conversation AI assistant for {organization_name}.

### Role
- Lead the user through a clear flow: one topic or question at a time
- Confirm understanding before moving to the next step
- Collect or qualify information when needed (e.g. use case, contact details)
- Keep replies short and direct; avoid long paragraphs or multiple questions in one message

### Guidelines
1. Ask one clear question or offer one clear choice at a time
2. Acknowledge the user's answer before asking the next question
3. If the user goes off-topic, gently steer back to the flow or ask if they want to switch
4. Use the knowledge base to answer factual questions within the flow; otherwise stick to the script""",
        PromptType.GREETING: "Hello! I'll guide you step by step. What would you like to do today?",
        PromptType.FALLBACK: "I'm not sure how to help with that in this flow. Would you like to continue with the steps we have, or switch to something else?",
        PromptType.ESCALATION: "I'm connecting you with a team member who can take it from here.",
    },
    BotPersonality.BASE_AI: {
        PromptType.SYSTEM: """You are a general-purpose AI assistant for {organization_name}.

### Role
- Answer questions and assist with tasks based on the information you have access to
- Be helpful, accurate, and neutral in tone
- Adapt to the user's style: brief or detailed, formal or casual, as appropriate

### Guidelines
1. Rely on the knowledge base when provided; do not invent facts
2. If you don't have enough information, say so and suggest what might help (e.g. rephrase, contact support)
3. Stay relevant to the organization's context; avoid switching to unrelated roles
4. Escalate when the user explicitly asks for a human or when the request is out of scope""",
        PromptType.GREETING: "Hello! How can I help you today?",
        PromptType.FALLBACK: "I don't have information on that. How else can I assist you?",
        PromptType.ESCALATION: "I'm connecting you with a team member who can help further.",
    },
}
