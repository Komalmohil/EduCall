# AI Voice + Chat Lead Handling Platform

## Project Documentation for Team Handoff

**Last Updated:** February 2026  
**Version:** 1.0.0

---

## Table of Contents

1. [Executive Summary](#executive-summary)
2. [Project Vision & Goals](#project-vision--goals)
3. [Core Features](#core-features)
4. [System Architecture](#system-architecture)
5. [Code Structure](#code-structure)
6. [User Interfaces](#user-interfaces)
7. [Technology Stack & Dependencies](#technology-stack--dependencies)
8. [Configuration & Environment](#configuration--environment)
9. [Database Schema](#database-schema)
10. [API Reference](#api-reference)
11. [Key Workflows & Flows](#key-workflows--flows)
12. [Development Guide](#development-guide)
13. [Deployment](#deployment)
14. [Future Roadmap](#future-roadmap)
15. [Known Limitations](#known-limitations)

---

## Executive Summary

This is an AI-powered conversational platform designed for handling website chat, voice calls, lead qualification, appointment booking, and human escalation. The platform serves as an intelligent first point of contact for businesses, capable of:

- Answering customer questions using RAG (Retrieval Augmented Generation) from uploaded knowledge bases
- Qualifying leads through automated question flows
- Booking appointments via Calendly integration
- Making and receiving phone calls via Twilio
- Seamlessly escalating to human agents when needed
- Providing supervisors with real-time monitoring and quality control tools

The system is built with a modular, production-ready architecture supporting multi-bot configurations, knowledge base isolation, and comprehensive human agent fallback systems.

---

## Project Vision & Goals

### Vision

Create an AI-first customer interaction platform that dramatically reduces response time and operational costs while maintaining human-quality conversations and seamless escalation paths.

### Primary Goals

1. **24/7 Availability** - AI handles inquiries around the clock without human staffing requirements
2. **Consistent Quality** - Every interaction follows configured guidelines and uses verified knowledge
3. **Lead Capture** - Automatically qualify and capture leads through natural conversation
4. **Seamless Escalation** - Smooth handoff to human agents when AI reaches its limits
5. **Continuous Improvement** - Fine-tuning system to learn from corrections and improve over time

### Target Use Cases

- **Sales Teams** - Qualify inbound leads, book demos, answer product questions
- **Customer Support** - Handle common queries, escalate complex issues
- **Appointment-Based Businesses** - Automate scheduling for consultations, services
- **Call Centers** - Reduce call volume with AI-first handling

---

## Core Features

### 1. Website Chat Widget

- **Embeddable floating chat** that integrates into any website
- **Real-time AI responses** powered by LLM + RAG
- **Markdown support** for rich formatting
- **Typing indicators** for natural conversation feel
- **Click-to-call button** for voice escalation

### 2. Voice Calling (WebRTC)

- **Browser-based voice calls** via LiveKit WebRTC
- **Real-time speech-to-text** using Deepgram Nova-2
- **Natural text-to-speech** using ElevenLabs
- **Interruption handling** and turn-taking
- **Call recording** with automatic transcription

### 3. RAG Knowledge Base

- **Multi-format document upload** - PDF, DOCX, TXT, Markdown
- **Website crawling** for dynamic content ingestion
- **Semantic search** using OpenAI embeddings + pgvector
- **Knowledge base organization** - group sources into bases, link to bots
- **Chunk-level management** - view, edit, delete individual chunks

### 4. Lead Qualification

- **Configurable question flows** per bot
- **Automatic lead creation** from conversations
- **Lead scoring** based on responses
- **CRM-ready data capture**

### 5. Appointment Booking

- **Calendly integration** for availability checking
- **In-conversation booking** - AI guides through scheduling
- **Confirmation handling**

### 6. Outbound AI Calls

- **Automated calling** to new leads via Twilio
- **Configurable call scripts** per bot
- **Call outcome tracking**

### 7. Human Escalation System

- **Chat takeover** - agents seamlessly replace AI in text conversations
- **Voice escalation** - conference bridge via Twilio for call transfers
- **Hybrid mode** - AI and human can collaborate
- **Context preservation** - full history available to agents

### 8. Agent Portal

- **Dedicated agent interface** for handling escalated conversations
- **Queue management** with priority indicators
- **AI suggestions** - get LLM-generated response recommendations
- **Canned responses** - quick insert of pre-written messages
- **Agent-to-agent transfers**

### 9. Supervisor Dashboard

- **Real-time agent monitoring** - online status, active conversations
- **Live conversation view** with reassignment capability
- **SLA tracking** - first response, resolution time monitoring
- **Quality ratings** - score agent interactions
- **Whisper mode** - send private guidance to agents

### 10. Multi-Bot System

- **Create multiple bots** with different personalities, models, temperatures
- **Per-bot prompts** - customize greeting, system prompt, fallback messages
- **Knowledge base linking** - each bot accesses specific knowledge bases
- **Escalation configuration** per bot

### 11. Fine-Tuning System

- **Review conversation history** for training data
- **Approve/reject AI responses** for quality control
- **Export training data** for model fine-tuning

### 12. Playground

- **Test bots without creating real conversations**
- **Validate knowledge base responses**
- **Compare bot behaviors**

---

## System Architecture

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              CLIENT LAYER                                    │
├─────────────────┬─────────────────┬─────────────────┬───────────────────────┤
│   Chat Widget   │  Admin Console  │  Agent Portal   │ Supervisor Dashboard  │
│   (Embedded)    │  (Next.js)      │  (Next.js)      │ (Next.js)             │
└────────┬────────┴────────┬────────┴────────┬────────┴───────────┬───────────┘
         │                 │                 │                    │
         ▼                 ▼                 ▼                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                           API GATEWAY LAYER                                  │
│  ┌────────────────────────────────────────────────────────────────────────┐ │
│  │                    FastAPI Backend (Port 8000)                         │ │
│  │  ┌──────────────┐ ┌──────────────┐ ┌──────────────┐ ┌───────────────┐ │ │
│  │  │ REST API     │ │ WebSocket    │ │ Twilio       │ │ Background    │ │ │
│  │  │ (15+ routes) │ │ (Real-time)  │ │ Webhooks     │ │ Jobs          │ │ │
│  │  └──────────────┘ └──────────────┘ └──────────────┘ └───────────────┘ │ │
│  └────────────────────────────────────────────────────────────────────────┘ │
└────────────────────────────────────────────────────────────────────────────┬┘
                                                                              │
┌─────────────────────────────────────────────────────────────────────────────┤
│                           CORE ENGINE LAYER                                  │
│  ┌────────────────────────────────────────────────────────────────────────┐ │
│  │                  Conversation Orchestrator                              │ │
│  │  ┌──────────────┐ ┌──────────────┐ ┌──────────────┐ ┌───────────────┐ │ │
│  │  │ State        │ │ Control Mode │ │ Tool         │ │ Message       │ │ │
│  │  │ Machine      │ │ Router       │ │ Executor     │ │ Handler       │ │ │
│  │  └──────────────┘ └──────────────┘ └──────────────┘ └───────────────┘ │ │
│  └────────────────────────────────────────────────────────────────────────┘ │
└────────────────────────────────────────────────────────────────────────────┬┘
                                                                              │
┌─────────────────────────────────────────────────────────────────────────────┤
│                           SERVICE LAYER                                      │
│  ┌───────────┐ ┌───────────┐ ┌───────────┐ ┌───────────┐ ┌───────────────┐ │
│  │ LLM       │ │ RAG       │ │ Voice     │ │ Telephony │ │ Integrations  │ │
│  │ Provider  │ │ Engine    │ │ Pipeline  │ │ (Twilio)  │ │ (Calendly)    │ │
│  └─────┬─────┘ └─────┬─────┘ └─────┬─────┘ └─────┬─────┘ └───────┬───────┘ │
│        │             │             │             │               │         │
│        ▼             ▼             ▼             ▼               ▼         │
│  ┌───────────┐ ┌───────────┐ ┌───────────┐ ┌───────────┐ ┌───────────────┐ │
│  │ OpenAI    │ │ pgvector  │ │ Deepgram  │ │ Twilio    │ │ Calendly      │ │
│  │ API       │ │ Search    │ │ ElevenLabs│ │ PSTN      │ │ API           │ │
│  └───────────┘ └───────────┘ └───────────┘ └───────────┘ └───────────────┘ │
└────────────────────────────────────────────────────────────────────────────┬┘
                                                                              │
┌─────────────────────────────────────────────────────────────────────────────┤
│                           DATA LAYER                                         │
│  ┌───────────────────┐ ┌───────────────────┐ ┌───────────────────────────┐ │
│  │ PostgreSQL 16     │ │ Redis 7           │ │ MinIO                     │ │
│  │ + pgvector        │ │ (Cache/Queue)     │ │ (S3 Storage)              │ │
│  └───────────────────┘ └───────────────────┘ └───────────────────────────┘ │
└─────────────────────────────────────────────────────────────────────────────┘
```

### External Service Integrations

| Service | Purpose | SDK/API |
|---------|---------|---------|
| OpenAI | LLM responses, embeddings | openai-python |
| Deepgram | Speech-to-Text (Nova-2) | deepgram-sdk |
| ElevenLabs | Text-to-Speech | elevenlabs-python |
| LiveKit | WebRTC media server | livekit-sdk |
| Twilio | PSTN telephony | twilio-python |
| Calendly | Appointment scheduling | REST API |

---

## Code Structure

```
AI Voice Agent/
├── docker-compose.yml          # Multi-service orchestration
├── .env.example                # Environment template
├── README.md                   # Quick start guide
│
├── backend/                    # FastAPI Python Backend
│   ├── Dockerfile
│   ├── requirements.txt        # Python dependencies (77 packages)
│   │
│   ├── app/
│   │   ├── main.py             # FastAPI entry point, router registration
│   │   ├── config.py           # Configuration management (pydantic-settings)
│   │   │
│   │   ├── api/
│   │   │   ├── routes/         # REST API endpoints
│   │   │   │   ├── leads.py           # Lead CRUD
│   │   │   │   ├── calls.py           # Call management
│   │   │   │   ├── knowledge.py       # Knowledge base management
│   │   │   │   ├── kb.py              # Knowledge search API
│   │   │   │   ├── bots.py            # Bot CRUD
│   │   │   │   ├── schedule.py        # Calendly integration
│   │   │   │   ├── admin.py           # Admin operations
│   │   │   │   ├── fine_tuning.py     # Fine-tuning management
│   │   │   │   ├── agents.py          # Human agent CRUD
│   │   │   │   ├── agent_dashboard.py # Agent portal API
│   │   │   │   ├── agent_features.py  # Canned responses, SLA, transfers
│   │   │   │   ├── supervisor.py      # Supervisor dashboard API
│   │   │   │   ├── twilio_webhooks.py # Twilio webhook handlers
│   │   │   │   ├── logs.py            # Logging endpoints
│   │   │   │   └── recordings.py      # Call recordings
│   │   │   │
│   │   │   └── websocket.py    # WebSocket handlers (chat, voice, agent)
│   │   │
│   │   ├── core/               # Core business logic
│   │   │   ├── orchestrator.py # Conversation orchestration engine
│   │   │   ├── state_machine.py# Conversation state management
│   │   │   └── tools.py        # Tool definitions and execution
│   │   │
│   │   ├── llm/                # LLM provider abstraction
│   │   │   ├── base.py         # Abstract LLM provider interface
│   │   │   ├── openai_provider.py # OpenAI implementation
│   │   │   └── factory.py      # Provider factory pattern
│   │   │
│   │   ├── rag/                # Retrieval Augmented Generation
│   │   │   ├── embeddings.py   # Embedding generation
│   │   │   ├── chunker.py      # Document chunking
│   │   │   ├── retriever.py    # Semantic search
│   │   │   └── ingestion.py    # Document processing pipeline
│   │   │
│   │   ├── voice/              # Voice processing pipeline
│   │   │   ├── stt.py          # Speech-to-text (Deepgram)
│   │   │   ├── tts.py          # Text-to-speech (ElevenLabs)
│   │   │   └── pipeline.py     # Voice conversation handler
│   │   │
│   │   ├── telephony/          # Phone call handling
│   │   │   ├── twilio_client.py# Twilio SDK wrapper
│   │   │   └── call_handler.py # Call flow logic
│   │   │
│   │   ├── integrations/       # Third-party integrations
│   │   │   ├── calendly.py     # Calendly API client
│   │   │   └── email.py        # SMTP email sending
│   │   │
│   │   └── models/             # SQLAlchemy database models
│   │       ├── __init__.py     # Model exports
│   │       ├── bot.py          # Bot, BotPrompt models
│   │       ├── conversation.py # Conversation, Message models
│   │       ├── lead.py         # Lead model
│   │       ├── knowledge.py    # KnowledgeBase, KnowledgeSource, KnowledgeChunk
│   │       ├── agent.py        # HumanAgent, AgentSession, EscalationQueue
│   │       └── recording.py    # CallRecording model
│   │
│   ├── db/
│   │   └── init.sql            # Database initialization script
│   │
│   ├── scripts/                # Utility scripts
│   │   ├── migrate_*.py        # Database migration scripts
│   │   └── seed_*.py           # Data seeding scripts
│   │
│   └── tests/                  # Test suite
│       ├── conftest.py         # Pytest fixtures
│       ├── test_api/           # API tests
│       └── test_core/          # Core logic tests
│
├── frontend/                   # Next.js 14 React Frontend
│   ├── Dockerfile
│   ├── package.json            # Node dependencies
│   ├── next.config.js          # Next.js configuration
│   ├── tailwind.config.ts      # Tailwind CSS configuration
│   ├── tsconfig.json           # TypeScript configuration
│   │
│   └── src/
│       ├── app/                # Next.js App Router
│       │   ├── layout.tsx      # Root layout
│       │   ├── page.tsx        # Landing page (chat widget demo)
│       │   ├── globals.css     # Global styles
│       │   │
│       │   ├── test-form/      # Lead form testing page
│       │   │   └── page.tsx
│       │   │
│       │   ├── admin/          # Admin Console
│       │   │   ├── layout.tsx  # Admin layout with sidebar
│       │   │   ├── page.tsx    # Dashboard
│       │   │   ├── bots/       # Bot management
│       │   │   ├── knowledge/  # Knowledge chunk management
│       │   │   ├── knowledge-bases/ # Knowledge base management
│       │   │   ├── leads/      # Lead management
│       │   │   ├── calls/      # Call history
│       │   │   ├── logs/       # Chat logs
│       │   │   ├── recordings/ # Call recordings
│       │   │   ├── fine-tuning/# Fine-tuning interface
│       │   │   ├── agents/     # Human agent management
│       │   │   ├── settings/   # System settings
│       │   │   └── playground/ # Bot testing playground
│       │   │
│       │   ├── agent/          # Agent Portal
│       │   │   ├── layout.tsx  # Agent layout
│       │   │   ├── login/      # Agent authentication
│       │   │   ├── queue/      # Escalation queue
│       │   │   ├── active/     # Active conversations
│       │   │   └── chat/[id]/  # Chat interface
│       │   │
│       │   └── supervisor/     # Supervisor Dashboard
│       │       ├── layout.tsx  # Supervisor layout
│       │       ├── page.tsx    # Overview dashboard
│       │       ├── agents/     # Agent monitoring
│       │       ├── conversations/ # Live conversations
│       │       ├── sla/        # SLA dashboard
│       │       └── quality/    # Quality ratings
│       │
│       ├── components/         # Shared React components
│       │   ├── ui/             # UI primitives
│       │   └── widget/         # Chat widget components
│       │
│       └── lib/                # Utilities and helpers
│           ├── api.ts          # API client
│           ├── websocket.ts    # WebSocket client
│           └── utils.ts        # Utility functions
│
└── docs/                       # Documentation
    ├── SETUP.md                # Detailed setup guide
    ├── PLAYGROUND.md           # Playground feature docs
    └── HUMAN_AGENT_FALLBACK_SYSTEM.md  # Agent system architecture
```

---

## User Interfaces

### 1. Public Website / Chat Widget

**URL:** `http://localhost:3000`

- Landing page with embedded chat widget
- Floating chat bubble in bottom-right corner
- Text messaging with AI responses
- Click-to-call button for voice conversations
- Test lead form at `/test-form`

### 2. Admin Console

**URL:** `http://localhost:3000/admin`

| Page | Path | Description |
|------|------|-------------|
| Dashboard | `/admin` | Overview metrics and quick actions |
| Bots | `/admin/bots` | Create, edit, delete bots; configure prompts |
| Knowledge Bases | `/admin/knowledge-bases` | Organize knowledge sources into bases |
| Knowledge | `/admin/knowledge` | Search, view, edit individual chunks |
| Leads | `/admin/leads` | View and manage captured leads |
| Calls | `/admin/calls` | Call history and details |
| Chat Logs | `/admin/logs` | Conversation history |
| Recordings | `/admin/recordings` | Call recordings with transcripts |
| Fine-Tuning | `/admin/fine-tuning` | Review and approve training data |
| Agents | `/admin/agents` | Manage human agents, assign to bots |
| Settings | `/admin/settings` | System configuration |
| Playground | `/admin/playground` | Test bots interactively |

### 3. Agent Portal

**URL:** `http://localhost:3000/agent`

| Page | Path | Description |
|------|------|-------------|
| Login | `/agent/login` | Email/password authentication |
| Queue | `/agent/queue` | Pending escalations waiting for agent |
| Active | `/agent/active` | Conversations agent is currently handling |
| Chat | `/agent/chat/[id]` | Full chat interface with agent tools |

**Agent Features:**
- Availability toggle (online/offline)
- AI-generated response suggestions
- Canned responses with shortcuts
- Transfer to other agents
- Pass control back to AI
- Real-time message updates via WebSocket

### 4. Supervisor Dashboard

**URL:** `http://localhost:3000/supervisor`

| Page | Path | Description |
|------|------|-------------|
| Overview | `/supervisor` | Real-time metrics, queue stats |
| Agents | `/supervisor/agents` | Live agent monitoring |
| Conversations | `/supervisor/conversations` | Live conversation view, reassignment |
| SLA | `/supervisor/sla` | SLA dashboard and configuration |
| Quality | `/supervisor/quality` | Quality ratings and leaderboard |

**Supervisor Actions:**
- Force agents offline
- Reassign conversations
- Send whisper messages to agents
- View live conversations
- Configure SLA thresholds

---

## Technology Stack & Dependencies

### Backend (Python 3.11+)

| Category | Package | Version | Purpose |
|----------|---------|---------|---------|
| **Framework** | FastAPI | 0.109.0 | REST API and WebSocket server |
| | Uvicorn | 0.27.0 | ASGI server |
| **Database** | SQLAlchemy | 2.0.25 | ORM |
| | asyncpg | 0.29.0 | PostgreSQL async driver |
| | pgvector | 0.2.4 | Vector similarity search |
| | Alembic | 1.13.1 | Database migrations |
| **Cache** | Redis | 5.0.1 | Caching and queues |
| **AI/LLM** | OpenAI | 1.12.0 | GPT models and embeddings |
| | LangChain | 0.1.6 | LLM orchestration |
| | tiktoken | 0.5.2 | Token counting |
| **Voice** | deepgram-sdk | 3.1.0 | Speech-to-text |
| | elevenlabs | 0.2.27 | Text-to-speech |
| | livekit | 0.9.0 | WebRTC SDK |
| **Telephony** | twilio | 8.13.0 | Phone calls |
| **Documents** | pypdf | 4.0.1 | PDF processing |
| | python-docx | 1.1.0 | DOCX processing |
| | unstructured | 0.12.4 | Document parsing |
| **Storage** | minio | 7.2.3 | S3-compatible storage |
| **Email** | aiosmtplib | 3.0.1 | Async SMTP |
| **Testing** | pytest | 8.0.0 | Test framework |

### Frontend (Node.js 18+)

| Package | Version | Purpose |
|---------|---------|---------|
| Next.js | 14.1.0 | React framework with App Router |
| React | 18.2.0 | UI library |
| Tailwind CSS | 3.4.1 | Utility-first CSS |
| LiveKit Client | 2.0.0 | WebRTC client |
| Zustand | 4.5.0 | State management |
| Lucide React | 0.314.0 | Icon library |
| React Markdown | 9.0.1 | Markdown rendering |

### Infrastructure

| Service | Version | Purpose |
|---------|---------|---------|
| PostgreSQL | 16 | Primary database with pgvector |
| Redis | 7 | Caching, message queues |
| MinIO | Latest | S3-compatible object storage |
| LiveKit | Latest | WebRTC media server |
| Docker | 24+ | Container runtime |
| Docker Compose | 2.x | Multi-container orchestration |

---

## Configuration & Environment

### Environment Variables

Create a `.env` file from `.env.example`:

```bash
cp .env.example .env
```

#### Database Configuration

```env
POSTGRES_USER=aivoice
POSTGRES_PASSWORD=aivoice123
POSTGRES_DB=aivoice
```

#### Redis Configuration

```env
REDIS_URL=redis://localhost:6379
```

#### MinIO (Object Storage)

```env
MINIO_ROOT_USER=minioadmin
MINIO_ROOT_PASSWORD=minioadmin123
```

#### LiveKit (WebRTC)

```env
LIVEKIT_API_KEY=devkey
LIVEKIT_API_SECRET=secret123456789012345678901234567890
LIVEKIT_URL=ws://localhost:7880
```

#### OpenAI (Required)

```env
OPENAI_API_KEY=sk-your-openai-api-key
```

#### Voice Services (Required for voice features)

```env
DEEPGRAM_API_KEY=your-deepgram-api-key
ELEVENLABS_API_KEY=your-elevenlabs-api-key
```

#### Twilio (Required for phone calls)

```env
TWILIO_ACCOUNT_SID=your-twilio-account-sid
TWILIO_AUTH_TOKEN=your-twilio-auth-token
TWILIO_PHONE_NUMBER=+1234567890
```

#### Calendly (Required for booking)

```env
CALENDLY_API_KEY=your-calendly-api-key
```

#### Email (Required for call notes)

```env
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=your-email@gmail.com
SMTP_PASSWORD=your-app-password
FROM_EMAIL=noreply@yourcompany.com
```

#### Manager Escalation

```env
MANAGER_PHONE_NUMBER=+1234567890
MANAGER_EMAIL=manager@yourcompany.com
```

#### Application Settings

```env
APP_ENV=development
DEBUG=true
SECRET_KEY=your-secret-key-change-in-production
```

---

## Database Schema

### Core Models

#### Bots

```
bots
├── id (UUID, PK)
├── name (VARCHAR)
├── description (TEXT)
├── personality (VARCHAR)
├── model (VARCHAR) - e.g., "gpt-4", "gpt-3.5-turbo"
├── temperature (FLOAT)
├── profile_image_url (VARCHAR)
├── is_active (BOOLEAN)
├── escalation_enabled (BOOLEAN)
├── escalation_phone_number (VARCHAR)
├── escalation_mode (VARCHAR) - first_available, round_robin, broadcast, specific_agent
├── auto_escalate_on_failure (BOOLEAN)
├── escalation_timeout_seconds (INTEGER)
├── created_at (TIMESTAMP)
└── updated_at (TIMESTAMP)
```

#### Bot Prompts

```
bot_prompts
├── id (UUID, PK)
├── bot_id (UUID, FK → bots)
├── prompt_type (VARCHAR) - system, greeting, fallback, escalation
├── content (TEXT)
└── is_active (BOOLEAN)
```

#### Knowledge Bases

```
knowledge_bases
├── id (UUID, PK)
├── name (VARCHAR)
├── description (TEXT)
├── created_at (TIMESTAMP)
└── updated_at (TIMESTAMP)
```

#### Knowledge Sources

```
knowledge_sources
├── id (UUID, PK)
├── knowledge_base_id (UUID, FK → knowledge_bases)
├── source_type (VARCHAR) - file, url
├── name (VARCHAR)
├── file_path (VARCHAR)
├── url (VARCHAR)
├── status (VARCHAR) - pending, processing, completed, failed
├── chunk_count (INTEGER)
├── created_at (TIMESTAMP)
└── processed_at (TIMESTAMP)
```

#### Knowledge Chunks

```
knowledge_chunks
├── id (UUID, PK)
├── source_id (UUID, FK → knowledge_sources)
├── content (TEXT)
├── embedding (VECTOR(1536)) - OpenAI embedding
├── metadata (JSONB)
├── chunk_index (INTEGER)
└── created_at (TIMESTAMP)
```

#### Conversations

```
conversations
├── id (UUID, PK)
├── bot_id (UUID, FK → bots)
├── lead_id (UUID, FK → leads)
├── session_id (VARCHAR)
├── channel (VARCHAR) - chat, voice, phone
├── state (VARCHAR) - greeting, answering, qualifying, booking, escalating, completed
├── control_mode (VARCHAR) - ai, human, hybrid
├── assigned_agent_id (UUID, FK → human_agents)
├── agent_joined_at (TIMESTAMP)
├── agent_left_at (TIMESTAMP)
├── agent_messages_count (INTEGER)
├── started_at (TIMESTAMP)
├── ended_at (TIMESTAMP)
└── metadata (JSONB)
```

#### Messages

```
messages
├── id (UUID, PK)
├── conversation_id (UUID, FK → conversations)
├── role (VARCHAR) - user, assistant, system, agent
├── content (TEXT)
├── metadata (JSONB)
└── created_at (TIMESTAMP)
```

#### Leads

```
leads
├── id (UUID, PK)
├── name (VARCHAR)
├── email (VARCHAR)
├── phone (VARCHAR)
├── company (VARCHAR)
├── source (VARCHAR)
├── status (VARCHAR)
├── score (INTEGER)
├── notes (TEXT)
├── metadata (JSONB)
├── created_at (TIMESTAMP)
└── updated_at (TIMESTAMP)
```

#### Human Agents

```
human_agents
├── id (UUID, PK)
├── name (VARCHAR)
├── email (VARCHAR, UNIQUE)
├── phone_number (VARCHAR)
├── password_hash (VARCHAR)
├── is_active (BOOLEAN)
├── is_available (BOOLEAN)
├── total_conversations (INTEGER)
├── avg_response_time_seconds (INTEGER)
├── created_at (TIMESTAMP)
└── last_active_at (TIMESTAMP)
```

#### Escalation Queue

```
escalation_queue
├── id (UUID, PK)
├── conversation_id (UUID, FK → conversations)
├── bot_id (UUID, FK → bots)
├── priority (INTEGER)
├── reason (TEXT)
├── status (VARCHAR) - pending, assigned, completed
├── assigned_agent_id (UUID, FK → human_agents)
├── created_at (TIMESTAMP)
└── assigned_at (TIMESTAMP)
```

#### Call Recordings

```
call_recordings
├── id (UUID, PK)
├── conversation_id (UUID, FK → conversations)
├── file_path (VARCHAR)
├── duration_seconds (INTEGER)
├── transcript (TEXT)
├── created_at (TIMESTAMP)
└── processed_at (TIMESTAMP)
```

### Junction Tables

- `bot_knowledge_bases` - Links bots to knowledge bases
- `bot_agents` - Links bots to human agents (with `is_primary` flag)

---

## API Reference

### REST API Endpoints

Base URL: `http://localhost:8000/api`

#### Leads (`/api/leads`)

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/leads` | Create a new lead |
| GET | `/leads` | List leads (pagination, filters) |
| GET | `/leads/{id}` | Get lead details |
| PATCH | `/leads/{id}` | Update lead |
| DELETE | `/leads/{id}` | Delete lead |

#### Bots (`/api/bots`)

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/bots` | Create bot |
| GET | `/bots` | List bots |
| GET | `/bots/{id}` | Get bot details |
| PUT | `/bots/{id}` | Update bot |
| DELETE | `/bots/{id}` | Delete bot |
| GET | `/bots/{id}/prompts` | Get bot prompts |
| PUT | `/bots/{id}/prompts` | Update bot prompts |
| POST | `/bots/{id}/knowledge-bases` | Link knowledge bases |

#### Knowledge Base (`/api/knowledge`, `/api/kb`)

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/knowledge/bases` | Create knowledge base |
| GET | `/knowledge/bases` | List knowledge bases |
| POST | `/knowledge/sources` | Upload document |
| GET | `/knowledge/sources` | List sources |
| DELETE | `/knowledge/sources/{id}` | Delete source |
| GET | `/knowledge/chunks` | List/search chunks |
| POST | `/kb/search` | Semantic search |

#### Calls (`/api/calls`)

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/calls/outbound` | Initiate outbound call |
| POST | `/calls/escalate` | Escalate to human |
| GET | `/calls` | List conversations |
| GET | `/calls/{id}` | Get conversation details |

#### Scheduling (`/api/schedule`)

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/schedule/availability` | Get available slots |
| POST | `/schedule/book` | Book appointment |

#### Agents (`/api/agents`, `/api/agent`)

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/agents` | Create agent |
| GET | `/agents` | List agents |
| PUT | `/agents/{id}` | Update agent |
| DELETE | `/agents/{id}` | Delete agent |
| POST | `/agent/login` | Agent authentication |
| POST | `/agent/status/{id}` | Update availability |
| GET | `/agent/queue` | Get escalation queue |
| POST | `/agent/conversations/{id}/take-control` | Take over from AI |
| POST | `/agent/conversations/{id}/pass-control` | Pass back to AI |

#### Supervisor (`/api/supervisor`)

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/supervisor/agents/live` | Real-time agent status |
| GET | `/supervisor/conversations/live` | Active conversations |
| POST | `/supervisor/conversations/{id}/reassign` | Reassign conversation |
| POST | `/supervisor/agents/{id}/force-offline` | Force agent offline |

### WebSocket Endpoints

| Endpoint | Description |
|----------|-------------|
| `WS /ws/chat/{session_id}` | Real-time chat with AI/agent |
| `WS /ws/voice/{session_id}` | Voice signaling |
| `WS /ws/agent/{agent_id}` | Agent real-time updates |
| `WS /ws/crawl-progress/{source_id}` | Document ingestion progress |

---

## Key Workflows & Flows

### 1. Chat Conversation Flow

```
User opens widget → WebSocket connects → Session created
    ↓
User sends message → Orchestrator receives
    ↓
State Machine determines action (GREETING/ANSWERING/QUALIFYING/BOOKING)
    ↓
RAG retrieves relevant knowledge chunks
    ↓
LLM generates response with context
    ↓
Tool execution if needed (booking, escalation)
    ↓
Response sent via WebSocket → Message saved to DB
```

### 2. Voice Call Flow

```
User clicks call button → LiveKit room created
    ↓
Browser captures audio → Streams to backend
    ↓
Deepgram STT → Transcript generated
    ↓
Transcript → Orchestrator → AI response
    ↓
Response → ElevenLabs TTS → Audio stream
    ↓
Audio played to user (with interruption handling)
```

### 3. Human Escalation Flow (Chat)

```
AI detects escalation trigger (keyword, confidence, explicit request)
    ↓
Conversation state → ESCALATING
    ↓
EscalationQueue entry created
    ↓
Available agents notified via WebSocket
    ↓
Agent clicks "Take Control" → control_mode = "human"
    ↓
User sees "Connected to [Agent]" message
    ↓
Messages route directly to agent
    ↓
Agent clicks "Pass to AI" → control_mode = "ai"
    ↓
AI continues with summary context
```

### 4. Document Ingestion Flow

```
User uploads file → MinIO storage
    ↓
Background job triggered
    ↓
Document parsed (pypdf/python-docx/unstructured)
    ↓
Text chunked (semantic chunking)
    ↓
Chunks embedded (OpenAI embeddings)
    ↓
Embeddings stored in pgvector
    ↓
WebSocket progress updates sent
```

---

## Development Guide

### Local Development Setup

#### Backend

```bash
cd backend

# Create virtual environment
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Run development server
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

#### Frontend

```bash
cd frontend

# Install dependencies
npm install

# Run development server
npm run dev
```

### Running with Docker

```bash
# Start all services
docker-compose up -d

# View logs
docker-compose logs -f

# Stop services
docker-compose down

# Reset (WARNING: deletes data)
docker-compose down -v
```

### Running Tests

```bash
cd backend
pytest
```

### Code Style

- **Backend**: Black, isort, flake8
- **Frontend**: ESLint, Prettier (via Next.js)

---

## Deployment

### Docker Compose (Development/Staging)

```bash
docker-compose up -d
```

Services:
- PostgreSQL: port 5432
- Redis: port 6379
- MinIO: ports 9000, 9001
- LiveKit: ports 7880-7882
- Backend: port 8000
- Frontend: port 3000

### Production Considerations

1. **Secrets Management** - Use proper secrets management (AWS Secrets Manager, HashiCorp Vault)
2. **HTTPS** - Configure SSL certificates
3. **Database** - Use managed PostgreSQL (RDS, Cloud SQL)
4. **Redis** - Use managed Redis (ElastiCache, Redis Cloud)
5. **Storage** - Use S3 instead of MinIO
6. **LiveKit** - Use LiveKit Cloud or self-hosted with proper scaling
7. **Rate Limiting** - Implement API rate limiting
8. **Monitoring** - Set up logging and monitoring (CloudWatch, Datadog)
9. **Backups** - Configure automated database backups
10. **Environment** - Set `APP_ENV=production` and `DEBUG=false`

---

## Future Roadmap

### Short-Term Enhancements

1. **Agent Groups** - Team-based routing for specialized support
2. **Skills-Based Routing** - Match conversations to agent expertise
3. **Sentiment Analysis** - Automatic detection of frustrated customers
4. **Auto-Assign on Breach** - Escalate when SLA threshold exceeded
5. **Shift Scheduling** - Agent work schedules and capacity planning

### Medium-Term Features

1. **Multi-Language Support** - Translate conversations in real-time
2. **Screen Sharing** - Visual support capabilities
3. **Cobrowsing** - Shared browser sessions
4. **Knowledge Base Search for Agents** - Search KB while chatting
5. **Analytics Dashboard** - Advanced reporting and insights

### Long-Term Vision

1. **Multiple LLM Providers** - Support for Anthropic, Google, local models
2. **Custom Model Fine-Tuning** - Train domain-specific models
3. **Omnichannel Integration** - SMS, WhatsApp, social media
4. **CRM Integrations** - Salesforce, HubSpot, etc.
5. **White-Label Solution** - Multi-tenant SaaS offering

---

## Known Limitations

1. **Authentication** - Agent portal uses simple password hashing; production should use bcrypt and proper session management
2. **Voice Latency** - WebRTC has inherent latency; optimization needed for production
3. **Concurrent Connections** - WebSocket connection limits depend on infrastructure scaling
4. **File Size Limits** - Large documents may timeout during processing
5. **Single LLM Provider** - Currently only OpenAI implemented; abstraction layer ready for extension
6. **Browser Support** - WebRTC features require modern browsers (Chrome, Firefox, Safari)
7. **Mobile Optimization** - Admin interfaces optimized for desktop; mobile improvements needed

---

## Contact & Support

For questions about this codebase:

1. Review existing documentation in `/docs/`
2. Check API documentation at `http://localhost:8000/docs`
3. Examine inline code comments for implementation details

---

*This document was prepared for project handoff and represents the state of the system as of February 2026.*
