"""Database models."""

from app.models.lead import Lead, LeadStatus
from app.models.conversation import Conversation, Message, ConversationChannel, ConversationState
from app.models.knowledge import KnowledgeSource, KnowledgeChunk, SourceType, SourceStatus, CrawlStatus
from app.models.bot import (
    KnowledgeBase,
    Bot,
    BotPrompt,
    CallRecording,
    FineTuneEntry,
    BotPersonality,
    BotModel,
    FallbackAction,
    PromptType,
    TranscriptionStatus,
    FineTuneStatus,
    bot_knowledge_bases,
    DEFAULT_PROMPTS,
)
from app.models.agent import (
    HumanAgent,
    AgentSession,
    EscalationQueue,
    EscalationMode,
    ControlMode,
    AgentRole,
    CannedResponse,
    QualityRating,
    SLAConfig,
    SLAEvent,
    WhisperMessage,
    AgentTransfer,
    bot_agents,
)
from app.models.admin_user import AdminUser
from app.models.admin_twilio_credentials import AdminTwilioCredentials
from app.models.admin_google_calendar_credentials import AdminGoogleCalendarCredentials
from app.models.booking import Booking
from app.models.webhook_integration import WebhookIntegration

__all__ = [
    # Lead
    "Lead",
    "LeadStatus",
    # Conversation
    "Conversation",
    "Message",
    "ConversationChannel",
    "ConversationState",
    # Knowledge
    "KnowledgeSource",
    "KnowledgeChunk",
    "SourceType",
    "SourceStatus",
    "CrawlStatus",
    # Bot
    "KnowledgeBase",
    "Bot",
    "BotPrompt",
    "CallRecording",
    "FineTuneEntry",
    "BotPersonality",
    "BotModel",
    "FallbackAction",
    "PromptType",
    "TranscriptionStatus",
    "FineTuneStatus",
    "bot_knowledge_bases",
    "DEFAULT_PROMPTS",
    # Human Agent
    "HumanAgent",
    "AgentSession",
    "EscalationQueue",
    "EscalationMode",
    "ControlMode",
    "AgentRole",
    "CannedResponse",
    "QualityRating",
    "SLAConfig",
    "SLAEvent",
    "WhisperMessage",
    "AgentTransfer",
    "bot_agents",
    # Admin (multi-tenant)
    "AdminUser",
    "AdminTwilioCredentials",
    "AdminGoogleCalendarCredentials",
    # Bookings (single source of truth for slots)
    "Booking",
    # Webhook integrations
    "WebhookIntegration",
]
