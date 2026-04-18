# AI Voice Assistant – Detailed Project Documentation

This document explains the working of the website, core technologies, database structure, every route/function, and project summary with future enhancements.

---

## Table of Contents

1. [How the Website Works](#1-how-the-website-works)
2. [Core Technologies and Why They Are Used](#2-core-technologies-and-why-they-are-used)
3. [Database Structure and Table Connectivity](#3-database-structure-and-table-connectivity)
4. [Route-by-Route and Function Reference](#4-route-by-route-and-function-reference)
5. [Overall Project Summary and Future Enhancements](#5-overall-project-summary-and-future-enhancements)

---

## 1. How the Website Works

### 1.1 High-Level Flow

The platform is an **AI-first customer interaction system** with:

- **Public site**: Embedded chat widget and optional click-to-call (WebRTC).
- **Admin console**: Bot configuration, knowledge bases, leads, calls, logs, agents, settings, playground.
- **Agent portal**: Human agents handle escalated chats (queue, take/pass control, send messages).
- **Supervisor dashboard**: Live agent/conversation monitoring, SLA, quality, reassignment, whisper.

**End-to-end (simplified):**

1. **Visitor** opens the site → Chat widget loads; optional voice via LiveKit.
2. **Chat**: WebSocket `WS /ws/chat/{session_id}` → Backend creates/loads `Conversation`, runs `ConversationOrchestrator` → State machine + RAG + LLM → Response sent over WebSocket; messages stored in DB.
3. **Voice (browser)**: LiveKit room → Audio to backend → Deepgram STT → Orchestrator → LLM → ElevenLabs TTS → Audio back to user.
4. **Voice (phone)**: Twilio calls hit `/api/twilio/voice/{id}` or `/api/twilio/voice-inbound` → TwiML connects to Media Stream WebSocket → Same AI pipeline over phone.
5. **Escalation**: AI or user triggers escalation → `EscalationQueue` entry → Agents see queue in Agent Portal → Agent takes control → `control_mode = human`; messages go to agent; agent can pass back to AI.
6. **Outbound calls**: Admin/API triggers outbound call for a lead → `POST /api/calls/outbound` → Twilio dials lead → Same voice pipeline.

### 1.2 Main Entry Points

| Entry Point | Purpose |
|------------|---------|
| **Frontend (Next.js)** | `localhost:3000` – landing, widget, admin, agent, supervisor UIs. |
| **Backend (FastAPI)** | `localhost:8000` – REST API, WebSockets, Twilio webhooks. |
| **WebSocket /chat/{session_id}** | Real-time chat: connect → optional greeting → user messages → orchestrator → AI/agent reply. |
| **WebSocket /voice/{session_id}** | Browser voice signaling (LiveKit). |
| **WebSocket /agent/{agent_id}** | Agent real-time updates (escalations, new messages, whispers). |
| **Twilio webhooks** | Inbound/outbound call handling, status, recording, escalation (conference). |

---

## 2. Core Technologies and Why They Are Used

### 2.1 Twilio

**What it is:** Cloud telephony (PSTN) – buy phone numbers, make/receive calls, send SMS.

**Why in this project:**

- **Outbound AI calls**: Call leads automatically (e.g. after form submit) using `POST /api/calls/outbound`; Twilio dials the lead and connects audio to the backend via Media Stream.
- **Inbound calls**: Configure Twilio number to hit `/api/twilio/voice-inbound`; creates a conversation and connects caller to the same AI voice pipeline.
- **Voice escalation**: When user asks for a human, the app can create a Twilio conference, put the caller in it, and dial an agent (or manager) into the same conference via `/api/twilio/escalate/{conversation_id}` and related webhooks (agent-join, conference-status, etc.).
- **Recording**: Twilio can record calls; recording webhook is at `/api/twilio/recording/{conversation_id}`.

**Config:** `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_PHONE_NUMBER`; optional `MANAGER_PHONE_NUMBER` for escalation.

---

### 2.2 Deepgram

**What it is:** Speech-to-Text (STT) API with strong streaming and low latency.

**Why in this project:**

- **Real-time transcription**: Voice (browser or phone) is sent as audio; Deepgram returns live transcripts (e.g. Nova-2) so the AI can respond to what the user said.
- **Call recordings**: Recordings can be sent to Deepgram for full transcript (e.g. in `logs.py` transcribe endpoint using Deepgram API).
- **Quality**: Chosen for accuracy and streaming support, which is critical for natural voice conversations.

**Config:** `DEEPGRAM_API_KEY`. Used in `app/voice/stt.py` (Deepgram STT implementation) and in recording transcription.

---

### 2.3 ElevenLabs

**What it is:** Text-to-Speech (TTS) API with natural-sounding voices.

**Why in this project:**

- **AI voice replies**: After the LLM produces text, ElevenLabs turns it into speech so the user hears a natural voice instead of a robotic one.
- **Configurable voice**: `ELEVENLABS_VOICE_ID` (e.g. Rachel) so each bot or deployment can have a consistent voice.

**Config:** `ELEVENLABS_API_KEY`, `ELEVENLABS_VOICE_ID`. Used in `app/voice/tts.py` and pipeline.

---

### 2.4 OpenAI

**What it is:** LLM and embeddings (e.g. GPT-4, text-embedding-3-small).

**Why in this project:**

- **Chat and voice replies**: All AI replies go through the LLM (model per bot: e.g. gpt-4o-mini, gpt-4o).
- **RAG**: Query embeddings from OpenAI; knowledge chunks are embedded with the same model so semantic search is consistent.
- **Structured behavior**: System prompts, greeting, fallback, escalation, and tools (RAG, book meeting, escalate) are all built for OpenAI-style chat completions and tool use.

**Config:** `OPENAI_API_KEY`, `OPENAI_MODEL`, `OPENAI_EMBEDDING_MODEL`. Used in `app/llm/openai_provider.py`, `app/rag/embedder.py`, and across orchestrator/tools.

---

### 2.5 LiveKit

**What it is:** WebRTC infrastructure (rooms, media routing).

**Why in this project:**

- **Browser voice**: Click-to-call in the widget uses WebRTC; LiveKit provides the server so browser audio is sent to the backend and TTS audio is sent back with low latency.
- **Scalability**: Handles many concurrent browser calls without each client connecting directly to the backend media pipeline.

**Config:** `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`. Used in `app/voice/livekit_handler.py` and frontend LiveKit client.

---

### 2.6 PostgreSQL / SQLite + pgvector (concept)

**What it is:** Primary database; pgvector adds vector type for embeddings (when using PostgreSQL).

**Why in this project:**

- **Storing conversations, leads, bots, agents, knowledge metadata, queue, SLA, etc.**
- **Vector search**: In production with PostgreSQL, `knowledge_chunks.embedding` can be a vector type and similarity search (e.g. for RAG) is done in the DB. The code also supports SQLite with embeddings stored as JSON and similarity computed in Python (`app/rag/retriever.py`).

**Config:** `DATABASE_URL` (e.g. `sqlite:///./aivoice.db` or `postgresql://...`). Async drivers: `sqlite+aiosqlite`, `postgresql+asyncpg`.

---

### 2.7 Redis

**What it is:** In-memory store for cache/queues.

**Why in this project:** Referenced in config (`REDIS_URL`) for caching or background job queues (e.g. outbound call scheduling, crawl jobs). Current code paths often use FastAPI background tasks or inline processing; Redis is the intended place to scale with queues/cache.

---

### 2.8 MinIO / S3

**What it is:** S3-compatible object storage.

**Why in this project:** Store uploaded knowledge files (PDF, DOCX, etc.) before they are parsed and chunked. RAG ingestion reads from MinIO (or S3) when processing file-based sources.

**Config:** `MINIO_ENDPOINT`, `MINIO_ACCESS_KEY`, `MINIO_SECRET_KEY`, `MINIO_BUCKET`, `MINIO_SECURE`.

---

### 2.9 Calendly

**What it is:** Scheduling and availability API.

**Why in this project:** “Book a meeting” flow: get availability (`GET /api/schedule/availability`) and create a booking (`POST /api/schedule/book`) for a lead. Integrates with the qualification/booking state in the conversation.

**Config:** `CALENDLY_API_KEY`, `CALENDLY_EVENT_TYPE_URI`. Implemented in `app/integrations/calendly.py`.

---

### 2.10 FastAPI + Uvicorn

**What it is:** Async Python web framework and ASGI server.

**Why in this project:** Single backend for REST, WebSockets, and Twilio webhooks; async fits I/O-heavy flows (DB, LLM, RAG, STT/TTS, external APIs). Dependency injection (`get_db`, etc.) and OpenAPI docs out of the box.

---

### 2.11 Next.js

**What it is:** React framework with App Router, SSR/SSG.

**Why in this project:** One frontend for landing, admin, agent, and supervisor; shared layout and routing; good fit for dashboard-style UIs and real-time updates (e.g. WebSocket or polling).

---

## 3. Database Structure and Table Connectivity

### 3.1 Entity Relationship Overview

**Mermaid diagram (for viewers that support Mermaid):**

```mermaid
erDiagram
    Bot ||--o{ BotPrompt : has
    Bot }o--o{ KnowledgeBase : "bot_knowledge_bases"
    Bot }o--o{ HumanAgent : "bot_agents"
    KnowledgeBase ||--o{ KnowledgeSource : contains
    KnowledgeSource ||--o{ KnowledgeChunk : has
    Lead ||--o{ Conversation : "lead_id"
    Bot ||--o{ Conversation : "bot_id"
    HumanAgent ||--o{ Conversation : "assigned_agent_id"
    Conversation ||--o{ Message : has
    Conversation ||--o{ EscalationQueue : "conversation_id"
    Conversation ||--o{ CallRecording : has
    HumanAgent ||--o{ EscalationQueue : "assigned_agent_id"
    Bot ||--o{ FineTuneEntry : has
    HumanAgent ||--o{ AgentSession : has
    HumanAgent ||--o{ CannedResponse : "agent_id"
    Bot ||--o{ CannedResponse : "bot_id"
    Conversation ||--o{ QualityRating : "conversation_id"
    HumanAgent ||--o{ QualityRating : "agent_id"
    Bot ||--o{ SLAConfig : "bot_id"
    Conversation ||--o{ SLAEvent : "conversation_id"
    HumanAgent ||--o{ SLAEvent : "agent_id"
    Conversation ||--o{ WhisperMessage : "conversation_id"
    HumanAgent ||--o{ WhisperMessage : "from/to_agent_id"
    Conversation ||--o{ AgentTransfer : "conversation_id"
    HumanAgent ||--o{ AgentTransfer : "from/to_agent_id"
```

**ASCII diagram:**

```
                    ┌─────────────────┐
                    │      Bot        │
                    │ id, name,       │
                    │ model, temp,    │
                    │ escalation_*    │
                    └────────┬────────┘
                             │
         ┌───────────────────┼───────────────────┐
         │                   │                   │
         ▼                   ▼                   ▼
┌─────────────────┐  ┌──────────────┐  ┌─────────────────┐
│   BotPrompt     │  │ bot_knowledge│  │   bot_agents     │
│ bot_id, type,   │  │   _bases     │  │ bot_id, agent_id,│
│ content         │  │ (bot_id, kb) │  │ is_primary       │
└─────────────────┘  └──────┬───────┘  └────────┬────────┘
                             │                   │
                             ▼                   ▼
                    ┌─────────────────┐  ┌─────────────────┐
                    │ KnowledgeBase   │  │   HumanAgent     │
                    │ id, name        │  │ id, email,       │
                    └────────┬────────┘  │ is_available     │
                             │          └────────┬────────┘
                             ▼                   │
                    ┌─────────────────┐          │
                    │ KnowledgeSource │          │
                    │ kb_id, type,    │          │
                    │ url, content    │          │
                    └────────┬────────┘          │
                             │                   │
                             ▼                   │
                    ┌─────────────────┐          │
                    │ KnowledgeChunk  │          │
                    │ source_id,      │          │
                    │ content,embedding│         │
                    └─────────────────┘          │
                                                 │
┌─────────────────┐                              │
│      Lead       │                              │
│ id, name, email,│                              │
│ phone, status   │                              │
└────────┬────────┘                              │
         │                                       │
         │    ┌─────────────────────────────────┘
         │    │
         ▼    ▼
┌─────────────────────────────────────────────────────────┐
│                   Conversation                           │
│ id, session_id, channel, bot_id, lead_id, state,        │
│ control_mode, assigned_agent_id, escalated, ...         │
└────────┬────────────────────────────────────────────────┘
         │
         ├──────────────────┬─────────────────────┐
         ▼                  ▼                     ▼
┌──────────────┐   ┌─────────────────┐   ┌─────────────────┐
│   Message    │   │ EscalationQueue  │   │  CallRecording   │
│ conv_id,     │   │ conv_id, bot_id, │   │ conv_id,         │
│ role, content│   │ assigned_agent_id│   │ transcript       │
└──────────────┘   └─────────────────┘   └─────────────────┘
         │
         │  (FineTuneEntry references bot_id + source_id = message_id)
         ▼
┌─────────────────┐
│  FineTuneEntry  │
│ bot_id, source_ │
│ type, original_ │
│ query/response  │
└─────────────────┘

Agent-related:
┌─────────────────┐     ┌─────────────────┐     ┌─────────────────┐
│  AgentSession   │     │  CannedResponse │     │  QualityRating   │
│ agent_id        │     │ bot_id, agent_id│     │ agent_id, conv  │
└─────────────────┘     └─────────────────┘     └─────────────────┘
┌─────────────────┐     ┌─────────────────┐     ┌─────────────────┐
│   SLAConfig     │     │    SLAEvent     │     │ WhisperMessage   │
│ bot_id          │     │ agent_id, conv  │     │ from/to_agent_id │
└─────────────────┘     └─────────────────┘     └─────────────────┘
┌─────────────────┐
│  AgentTransfer  │
│ from/to_agent_id│
│ conversation_id │
└─────────────────┘
```

### 3.2 Table Descriptions and Relationships

| Table | Purpose | Key relations |
|-------|---------|----------------|
| **bots** | AI bot config (name, model, temperature, escalation settings). | Has many BotPrompt; many-to-many with KnowledgeBase via bot_knowledge_bases; many-to-many with HumanAgent via bot_agents. |
| **bot_prompts** | Per-bot prompts (system, greeting, fallback, escalation, qualification). | bot_id → bots. |
| **knowledge_bases** | Container for sources (e.g. “Product KB”). | Many-to-many with Bot; one-to-many KnowledgeSource. |
| **bot_knowledge_bases** | Junction: which bots use which knowledge bases. | bot_id → bots, knowledge_base_id → knowledge_bases. |
| **knowledge_sources** | Single source (file, URL, manual, FAQ). | knowledge_base_id → knowledge_bases; one-to-many KnowledgeChunk. |
| **knowledge_chunks** | Chunked text + embedding for RAG. | source_id → knowledge_sources. |
| **leads** | Contact and qualification data. | Referenced by Conversation (lead_id). |
| **conversations** | One chat or call session. | bot_id → bots, lead_id → leads, assigned_agent_id → human_agents; has Message, EscalationQueue, CallRecording. |
| **messages** | One message in a conversation (user/assistant/agent/system). | conversation_id → conversations; sender_agent_id → human_agents. |
| **human_agents** | Human agent user (login, availability). | Many-to-many with Bot via bot_agents; has Conversation (assigned), EscalationQueue, AgentSession, CannedResponse, QualityRating, SLAEvent, WhisperMessage, AgentTransfer. |
| **bot_agents** | Junction: which agents serve which bots; is_primary for voice. | bot_id → bots, agent_id → human_agents. |
| **escalation_queue** | Pending human takeover requests. | conversation_id → conversations, bot_id → bots, assigned_agent_id → human_agents. |
| **call_recordings** | Twilio recording metadata and transcript. | conversation_id → conversations. |
| **fine_tune_entries** | Training data from chat/call (query, response, improved). | bot_id → bots; source_id can reference message or recording. |
| **agent_sessions** | Agent WebSocket session / online tracking. | agent_id → human_agents. |
| **canned_responses** | Reusable reply templates. | bot_id (optional), agent_id (optional). |
| **quality_ratings** | Ratings for agent conversations. | conversation_id, agent_id, rated_by_id → human_agents. |
| **sla_configs** | SLA thresholds (first response, resolution, etc.). | bot_id (optional). |
| **sla_events** | Warnings/breaches. | conversation_id, agent_id. |
| **whisper_messages** | Supervisor → agent private message. | conversation_id, from_agent_id, to_agent_id. |
| **agent_transfers** | Transfer conversation from one agent to another. | conversation_id, from_agent_id, to_agent_id. |

---

## 4. Route-by-Route and Function Reference

Below, for each route module, we list **route → handler function → what it does → main DB/models and internal calls**.

---

### 4.1 `main.py` (App Entry)

| Function | What it does | Connected to |
|----------|--------------|--------------|
| `lifespan(app)` | On startup: `init_db()` (create tables). On shutdown: no-op. | `app.db.database.init_db`, `app.models` |
| `root()` | GET `/`: returns app name, version, status. | `app.config.settings` |
| `health_check()` | GET `/health`: returns `{"status": "healthy"}`. | — |

Routers included: leads, calls, knowledge, knowledge_bases, schedule, admin, twilio_webhooks, logs, fine_tuning, agents, agent_dashboard, agent_features, supervisor; plus WebSocket router at `/ws`.

---

### 4.2 `/api/leads` – `routes/leads.py`

| Route | Handler | What it does | DB / internal |
|-------|---------|--------------|----------------|
| POST `` | `create_lead` | Creates lead from LeadCreate; optionally could schedule outbound call (commented). | `Lead`; `get_db`; `trigger_outbound_call` (commented) → `app.telephony.outbound.schedule_outbound_call` |
| GET `` | `list_leads` | Lists leads with optional status, is_test, limit, offset. | `Lead`; `select`, `order_by`, `limit`, `offset` |
| GET `/{lead_id}` | `get_lead` | Returns one lead by UUID. | `Lead`; 404 if not found |
| PATCH `/{lead_id}` | `update_lead` | Updates lead from LeadUpdate (name, email, phone, status, score, notes, qualification_answers). | `Lead`; `setattr` from model_dump |
| DELETE `/{lead_id}` | `delete_lead` | Deletes lead. | `Lead`; `db.delete` |
| GET `/stats/overview` | `get_lead_stats` | Counts total leads, by status, test vs production. | `Lead`; `func.count`, `group_by` |

Helper: `trigger_outbound_call(lead_id, db)` – would call `app.telephony.outbound.schedule_outbound_call` (used only when background task is enabled).

---

### 4.3 `/api/calls` – `routes/calls.py`

| Route | Handler | What it does | DB / internal |
|-------|---------|--------------|----------------|
| POST `/outbound` | `initiate_outbound_call` | Validates lead, checks business hours (unless force), creates Conversation (OUTBOUND), increments lead call_attempts, calls TwilioProvider.start_outbound_call with voice/status webhook URLs; updates conversation with call_sid. | `Lead`, `Conversation`; `app.telephony.twilio_provider.TwilioProvider`; `settings` |
| POST `/escalate` | `escalate_call` | Sets conversation to escalated, state ESCALATING; in full implementation would create Twilio conference and dial manager. | `Conversation`; `settings.manager_phone_number` |
| GET `` | `list_calls` | Lists conversations with optional channel, escalated, limit, offset. | `Conversation`; `CallResponse` shape |
| GET `/{conversation_id}` | `get_call` | One conversation by ID. | `Conversation` |
| GET `/{conversation_id}/transcript` | `get_call_transcript` | Returns conversation transcript, messages, summary. | `Conversation`, `Message` |
| GET `/stats/overview` | `get_call_stats` | Total calls, by channel, escalated count, escalation rate, avg duration. | `Conversation`; `func.count`, `func.avg` |

---

### 4.4 `/api/kb` – `routes/knowledge.py` (Legacy KB API)

| Route | Handler | What it does | DB / internal |
|-------|---------|--------------|----------------|
| POST `/sources/upload` | `upload_source` | Accepts file (PDF, DOCX, TXT, MD, PPTX); creates KnowledgeSource; calls `process_uploaded_file`. | `KnowledgeSource`; `app.rag.ingestion.process_uploaded_file` |
| POST `/sources` | `upload_source_legacy` | Delegates to `upload_source`. | Same |
| POST `/sources/crawl` | `add_web_source` | Creates KnowledgeSource (WEB_CRAWL), enqueues `crawl_with_progress`. | `KnowledgeSource`; `crawl_with_progress` → `app.rag.ingestion.crawl_and_process_inline`, `crawl_progress_manager.broadcast_progress` |
| POST `/sources/manual` | `add_manual_text` | Creates KnowledgeSource (MANUAL), calls `process_manual_text`. | `KnowledgeSource`; `app.rag.ingestion.process_manual_text` |
| PUT `/sources/{id}/manual` | `update_manual_text` | Updates name/content/tags; deletes chunks; re-runs `process_manual_text`. | `KnowledgeSource`, `KnowledgeChunk`; `process_manual_text` |
| GET `/sources` | `list_sources` | Lists sources with optional status, type, tag, search. | `KnowledgeSource` |
| GET `/sources/{id}` | `get_source` | One source. | `KnowledgeSource` |
| DELETE `/sources/{id}` | `delete_source` | Deletes chunks then source. | `KnowledgeChunk`, `KnowledgeSource` |
| POST `/sources/{id}/sync` | `sync_source` | Deletes chunks, sets PENDING; re-processes by type (crawl, manual, FAQ or fail for file). | `KnowledgeSource`, `KnowledgeChunk`; `crawl_and_process_inline`, `process_manual_text`, `process_faq_source` |
| POST `/sources/{id}/reindex` | `reindex_source` | Delegates to `sync_source`. | Same |
| POST `/sources/bulk` | `bulk_action` | Bulk delete or resync by source_ids. | `KnowledgeChunk`, `KnowledgeSource`; ingestion functions |
| GET `/sources/{id}/chunks` | `get_source_chunks` | Paginated chunks for source. | `KnowledgeChunk` |
| POST `/search` | `search_knowledge` | Hybrid (vector + keyword) search. | `app.rag.retriever.hybrid_search` |
| GET `/stats` | `get_knowledge_stats` | Total sources/chunks, by status/type, recent sources. | `KnowledgeSource`, `KnowledgeChunk` |
| GET `/types` | `get_source_types` | Returns supported file types and other types (web_crawl, manual). | — |

`crawl_with_progress(source_id, max_depth, max_pages)` uses `AsyncSessionLocal`, loads source, runs `crawl_and_process_inline` with progress_callback that calls `crawl_progress_manager.broadcast_progress`.

---

### 4.5 `/api/schedule` – `routes/schedule.py`

| Route | Handler | What it does | DB / internal |
|-------|---------|--------------|----------------|
| GET `/availability` | `get_availability` | If no Calendly key: mock slots. Else: `get_calendly_availability`. | `app.integrations.calendly.get_calendly_availability` |
| POST `/book` | `book_appointment` | Loads lead; if no Calendly: mock booking and update lead; else `create_calendly_booking` and update lead (booking_status, booking_link, booked_at). | `Lead`; `app.integrations.calendly.create_calendly_booking` |
| DELETE `/book/{booking_id}` | `cancel_booking` | Mock or `cancel_calendly_booking`. | `app.integrations.calendly.cancel_calendly_booking` |
| GET `/event-types` | `list_event_types` | Mock or `get_calendly_event_types`. | `app.integrations.calendly.get_calendly_event_types` |

---

### 4.6 `/api/admin` – `routes/admin.py`

| Route | Handler | What it does | DB / internal |
|-------|---------|--------------|----------------|
| GET `/dashboard` | `get_dashboard_stats` | Aggregates: total/today leads, conversations, KB sources/chunks, escalation rate, booking rate. | `Lead`, `Conversation`, `KnowledgeSource`, `KnowledgeChunk`; `func.count` |
| GET `/config` | `get_system_config` | Returns SystemConfig from settings (business hours, outbound delay/retries, chunk/retrieval params). | `settings` |
| GET `/settings-keys` | `get_settings_keys` | Returns masked API keys and config for settings UI. | `settings`; `_mask()` |
| GET `/prompts` | `list_prompts` | Returns list of prompt templates (system, greeting, qualification_intro, booking, escalation) with `get_default_system_prompt()`. | `get_default_system_prompt()` |
| GET `/qualification-flow` | `get_qualification_flow` | Returns qualification questions (project_type, timeline, budget_range, decision_maker, description). | — |
| GET `/voice-options` | `get_voice_options` | Returns list of TTS voices (ElevenLabs + OpenAI) and current voice_id. | `settings.elevenlabs_voice_id` |
| GET `/analytics` | `get_analytics` | Leads by day, conversations by channel, lead funnel by status for last N days. | `Lead`, `Conversation`; `func.date_trunc`, `group_by` |

---

### 4.7 `/api/bots` – `routes/bots.py`

| Route | Handler | What it does | DB / internal |
|-------|---------|--------------|----------------|
| GET `` | `list_bots` | Lists bots with optional is_active; selectinload knowledge_bases; per-bot conversation_count and knowledge_base_count. | `Bot`, `Conversation`; `selectinload(Bot.knowledge_bases)` |
| POST `` | `create_bot` | Maps personality/model/fallback enums; creates Bot; creates BotPrompt from DEFAULT_PROMPTS; links KnowledgeBases if ids given; flush/commit and returns bot with prompts and KBs. | `Bot`, `BotPrompt`, `KnowledgeBase`; `DEFAULT_PROMPTS` |
| GET `/{bot_id}` | `get_bot` | Loads bot with knowledge_bases; loads prompts; conversation_count; returns full bot dict. | `Bot`, `BotPrompt`, `Conversation` |
| PUT `/{bot_id}` | `update_bot` | Updates bot fields; if is_default_for_calls, unsets other bots’ is_default_for_calls. | `Bot`; `update(Bot)` |
| DELETE `/{bot_id}` | `delete_bot` | Deletes BotPrompt, FineTuneEntry, then bot. | `Bot`, `BotPrompt`, `FineTuneEntry` |
| GET `/{bot_id}/prompts` | `get_bot_prompts` | Returns prompts keyed by prompt_type. | `Bot`, `BotPrompt` |
| PUT `/{bot_id}/prompts/{prompt_type}` | `update_bot_prompt` | Creates or updates one BotPrompt by type. | `Bot`, `BotPrompt`; `PromptType` |
| PUT `/{bot_id}/prompts` | `update_bot_prompts_bulk` | Updates multiple prompts from request.prompts dict. | `Bot`, `BotPrompt` |
| POST `/{bot_id}/knowledge-bases` | `link_knowledge_bases` | Appends KnowledgeBases to bot (by ids) if not already linked. | `Bot`, `KnowledgeBase`; `selectinload(Bot.knowledge_bases)` |
| DELETE `/{bot_id}/knowledge-bases/{kb_id}` | `unlink_knowledge_base` | Removes one KB from bot.knowledge_bases. | `Bot` |
| POST `/{bot_id}/test` | `test_bot` | Loads bot and prompts; gets system prompt; runs semantic_search on bot’s KBs; builds strict-instruction + context; calls OpenAI chat completion; returns response and sources. | `Bot`, `BotPrompt`; `app.rag.retriever.semantic_search`; `openai` |
| POST `/{bot_id}/retrain` | `retrain_bot` | Marks approved FineTuneEntry as APPLIED, sets bot.last_trained_at. | `Bot`, `FineTuneEntry` |

---

### 4.8 `/api/knowledge` – `routes/knowledge_bases.py`

Knowledge bases and their sources (all sources belong to a KB).

| Route | Handler | What it does | DB / internal |
|-------|---------|--------------|----------------|
| GET `/bases` | `list_knowledge_bases` | Paginated list; per-KB source_count and total_chunks (subqueries). | `KnowledgeBase`, `KnowledgeSource`, `KnowledgeChunk` |
| POST `/bases` | `create_knowledge_base` | Name uniqueness (case-insensitive); creates KnowledgeBase. | `KnowledgeBase` |
| GET `/bases/{kb_id}` | `get_knowledge_base` | One KB with source_count and total_chunks. | Same |
| PUT `/bases/{kb_id}` | `update_knowledge_base` | Update name/description; uniqueness check. | `KnowledgeBase` |
| DELETE `/bases/{kb_id}` | `delete_knowledge_base` | Deletes bot_knowledge_bases links, chunks for KB sources, sources, then KB. | `bot_knowledge_bases`, `KnowledgeChunk`, `KnowledgeSource`, `KnowledgeBase` |
| GET `/bases/{kb_id}/sources` | `list_knowledge_base_sources` | Paginated sources for KB. | `KnowledgeBase`, `KnowledgeSource` |
| POST `/bases/{kb_id}/sources/upload` | `upload_source_to_kb` | Same as KB upload: create source, `process_uploaded_file`. | `KnowledgeSource`; `app.rag.ingestion.process_uploaded_file` |
| POST `.../sources/crawl` | `add_crawl_source_to_kb` | Creates WEB_CRAWL source; background task runs `crawl_and_process_inline`. | `KnowledgeSource`; `app.rag.ingestion.crawl_and_process_inline` |
| POST `.../sources/manual` | `add_manual_source_to_kb` | Creates MANUAL source; `process_manual_text`. | `KnowledgeSource`; `process_manual_text` |
| POST `.../sources/faq` | `add_faq_source_to_kb` | Creates FAQ source with extra_data faq_entries; `process_faq_source`. | `KnowledgeSource`; `app.rag.ingestion.process_faq_source` |
| GET `.../sources/{source_id}` | `get_kb_source` | One source in KB (`_get_kb_source`). | `_ensure_kb_exists`, `KnowledgeSource` |
| DELETE `.../sources/{source_id}` | `delete_kb_source` | Deletes chunks and source. | `KnowledgeChunk`, `KnowledgeSource` |
| PUT `.../sources/{source_id}/faq` | `update_faq_source` | Updates name/entries; deletes chunks; re-runs `process_faq_source`. | `KnowledgeSource`, `KnowledgeChunk`; `process_faq_source` |
| PUT `.../sources/{source_id}/manual` | `update_manual_source` | Same for manual; `process_manual_text`. | Same pattern |
| PUT `.../sources/{source_id}/crawl` | `update_crawl_source` | Updates name, url, extra_data (max_depth, max_pages); no re-crawl. | `KnowledgeSource` |
| PATCH `.../sources/{source_id}` | `update_source_name` | Updates source name only. | `KnowledgeSource` |
| POST `.../sources/{source_id}/sync` | `sync_kb_source` | Deletes chunks; re-processes by type (crawl/manual/FAQ or fail). | `KnowledgeChunk`; ingestion functions |

Helpers: `_ensure_kb_exists(kb_id, db)`, `_get_kb_source(kb_id, source_id, db)`.

---

### 4.9 `/api/twilio` – `routes/twilio_webhooks.py`

| Route | Handler | What it does | DB / internal |
|-------|---------|--------------|----------------|
| POST `/voice/{conversation_id}` | `voice_webhook` | Twilio inbound/answered; updates conversation call_sid and state GREETING; returns TwiML: Say + Connect to Media Stream WebSocket (`/ws/twilio-stream/{conversation_id}`). | `Conversation`; `generate_twiml_response` |
| POST `/voice-inbound` | `inbound_voice_webhook` | Creates new Conversation (channel INBOUND*); returns TwiML to connect to same Media Stream WebSocket. | `Conversation`; *Note: INBOUND may need to be added to ConversationChannel enum (currently CHAT, VOICE_WEB, VOICE_PHONE, OUTBOUND). |
| POST `/status/{conversation_id}` | `status_webhook` | Updates conversation on CallStatus (completed/failed/busy/no-answer → ENDED; in-progress → ACTIVE); sets call_duration if provided. | `Conversation` |
| POST `/gather/{conversation_id}` | `gather_webhook` | DTMF: digits "0" → TwiML to dial manager_phone_number; else reconnect to stream. | `settings.manager_phone_number` |
| POST `/recording/{conversation_id}` | `recording_webhook` | Stores recording URL/duration in conversation metadata (or could create CallRecording). | `Conversation` |
| POST `/escalate/{conversation_id}` | `escalate_to_human` | Loads conversation and bot; gets escalation_phone or manager_phone; sets conversation escalated/state ESCALATING; returns TwiML to put caller in Twilio Conference; optionally dials agent into conference (TwilioClient.calls.create) with agent-join/status callbacks. | `Conversation`, `Bot`; `twilio.rest.Client` |
| POST `/agent-join/{conversation_id}` | `agent_join_conference` | Sets conversation state LISTENING, control_mode human, agent_joined_at; returns TwiML to dial agent into same conference. | `Conversation` |
| POST `/conference-status/{conversation_id}` | `conference_status_webhook` | On conference-end sets conversation ENDED. | `Conversation` |
| POST `/agent-status/{conversation_id}` | `agent_call_status_webhook` | Logs agent call status (e.g. busy/no-answer); could retry or leave caller in queue. | — |
| POST `/transfer/{conversation_id}` | `transfer_call` | Cold transfer: TwilioClient updates call with TwiML to Dial to_number; marks conversation escalated. | `Conversation`; Twilio client |

---

### 4.10 `/api/logs` – `routes/logs.py`

| Route | Handler | What it does | DB / internal |
|-------|---------|--------------|----------------|
| GET `/conversations` | `list_conversations` | Filters by channel, bot_id, search (transcript/session_id); adds message_count, has_recording, bot_name. | `Conversation`, `Message`, `CallRecording`; `selectinload(Conversation.bot)` |
| GET `/conversations/{id}` | `get_conversation` | Full conversation with messages and recording. | `Conversation`, `Message`, `CallRecording` |
| GET `/conversations/{id}/messages` | `get_conversation_messages` | Paginated messages. | `Message` |
| GET `/recordings` | `list_recordings` | Join CallRecording + Conversation; optional transcription_status filter. | `CallRecording`, `Conversation` |
| GET `/recordings/{id}` | `get_recording` | One recording with conversation and messages. | `CallRecording`, `Conversation`, `Message` |
| POST `/recordings/{id}/transcribe` | `transcribe_recording` | Sets PROCESSING; if Deepgram key, downloads audio and POSTs to Deepgram; stores transcript and COMPLETED/FAILED. | `CallRecording`; httpx + Deepgram API |
| GET `/stats` | `get_logs_stats` | Counts by channel (chat, voice_web, voice_phone), total recordings, pending/completed transcriptions. | `Conversation`, `CallRecording` |

---

### 4.11 `/api/fine-tuning` – `routes/fine_tuning.py`

| Route | Handler | What it does | DB / internal |
|-------|---------|--------------|----------------|
| GET `` | `list_fine_tune_entries` | List with bot_id, status filters; includes bot_name. | `FineTuneEntry`, `Bot` |
| POST `` | `create_fine_tune_entry` | Creates entry (bot_id, source_type, source_id, original_query/response, improved_response). | `FineTuneEntry`, `Bot` |
| POST `/from-message` | `create_from_message` | Gets assistant message and preceding user message; creates FineTuneEntry from conversation’s bot_id. | `Message`, `Conversation`, `FineTuneEntry` |
| GET `/{entry_id}` | `get_fine_tune_entry` | One entry with bot_name. | `FineTuneEntry`, `Bot` |
| PUT `/{entry_id}` | `update_fine_tune_entry` | Updates improved_response, reviewer_notes, status (and approved_at/applied_at when applicable). | `FineTuneEntry` |
| POST `/{entry_id}/approve` | `approve_fine_tune_entry` | Sets status APPROVED (requires improved_response). | `FineTuneEntry` |
| POST `/{entry_id}/reject` | `reject_fine_tune_entry` | Sets status REJECTED. | `FineTuneEntry` |
| DELETE `/{entry_id}` | `delete_fine_tune_entry` | Deletes entry. | `FineTuneEntry` |
| POST `/bulk-approve` | `bulk_approve_entries` | Approves multiple entries (with improved_response). | `FineTuneEntry` |
| GET `/stats/summary` | `get_fine_tuning_stats` | Counts by status and by source_type (chat/call). | `FineTuneEntry` |

---

### 4.12 `/api/agents` – `routes/agents.py`

| Route | Handler | What it does | DB / internal |
|-------|---------|--------------|----------------|
| GET `` | `list_agents` | Lists agents with optional is_active, is_available; per-agent active_conversations_count. | `HumanAgent`, `Conversation`; `selectinload(HumanAgent.bots)` |
| POST `` | `create_agent` | Email uniqueness; creates HumanAgent with hashed password (hashlib.sha256). | `HumanAgent`; `hash_password` |
| GET `/{agent_id}` | `get_agent` | One agent with bots, total_conversations, active_conversations_count. | `HumanAgent`, `Conversation` |
| PUT `/{agent_id}` | `update_agent` | Update name, email, phone, password, is_active. | `HumanAgent` |
| DELETE `/{agent_id}` | `delete_agent` | Fails if active conversations; deletes AgentSession, bot_agents rows, then agent. | `HumanAgent`, `AgentSession`, `bot_agents` |
| GET `/{agent_id}/bots` | `get_agent_bots` | Bots assigned to agent. | `HumanAgent` |
| POST `/{agent_id}/bots` | `assign_bots_to_agent` | Replaces agent’s bots with request.bot_ids. | `HumanAgent`, `Bot` |
| GET `/{agent_id}/conversations` | `get_agent_conversations` | Conversations assigned to agent (optional active_only). | `Conversation` |
| GET `/by-bot/{bot_id}` | `get_bot_agents` | Agents for bot and primary agent from bot_agents. | `Bot`, `bot_agents` |
| POST `/by-bot/{bot_id}` | `assign_agents_to_bot` | Replaces bot’s agents; sets is_primary from request.primary_agent_id. | `Bot`, `HumanAgent`, `bot_agents`; `insert(bot_agents)` |
| PUT `/by-bot/{bot_id}/escalation-config` | `update_bot_escalation_config` | Updates bot escalation fields. | `Bot` |
| GET `/stats/overview` | `get_agent_stats` | Total/active/available agents, pending escalations, active agent conversations. | `HumanAgent`, `EscalationQueue`, `Conversation` |

---

### 4.13 `/api/agent` – `routes/agent_dashboard.py`

| Route | Handler | What it does | DB / internal |
|-------|---------|--------------|----------------|
| POST `/login` | `agent_login` | Validates email + SHA256 password; returns agent_id, name, email. | `HumanAgent`; hashlib |
| POST `/status/{agent_id}` | `update_agent_status` | Sets is_available and last_active_at. | `HumanAgent` |
| GET `/queue` | `get_escalation_queue` | Pending EscalationQueue for agent’s bots (or unassigned); includes conversation, recent messages, bot_name. | `HumanAgent`, `EscalationQueue`, `Message`; `selectinload` |
| GET `/active` | `get_active_conversations` | Conversations where assigned_agent_id = agent and not ended; unread_count, last_message. | `Conversation`, `Message` |
| POST `/conversations/{id}/take-control` | `take_control` | Sets assigned_agent_id, control_mode human, agent_joined_at, state LISTENING; updates EscalationQueue to assigned; adds system message; increments agent total_conversations; returns full history via `get_conversation_history`. | `Conversation`, `EscalationQueue`, `Message`, `HumanAgent`; `get_conversation_history` |
| POST `/conversations/{id}/pass-control` | `pass_control` | Sets control_mode ai, agent_left_at, state ANSWERING; marks queue completed; adds system context message and user-visible “back to AI” message. | `Conversation`, `EscalationQueue`, `Message` |
| POST `/conversations/{id}/message` | `send_agent_message` | Appends Message (role agent), increments agent_messages_count. | `Message`, `Conversation`, `HumanAgent` |
| GET `/conversations/{id}/history` | `get_conversation_history` | Full conversation with bot_name, agent_name, messages. | `Conversation`, `Message`; `selectinload` |
| POST `/conversations/{id}/ai-suggestion` | `get_ai_suggestion` | Last user message + recent history → OpenAI completion for suggested reply (for agent). | `Conversation`, `Message`; `openai` |
| POST `/escalate/{conversation_id}` | `create_escalation` | Creates EscalationQueue; sets conversation escalated, state ESCALATING. | `Conversation`, `EscalationQueue` |

---

### 4.14 `/api/agent-features` – `routes/agent_features.py`

Canned responses, quality ratings, SLA config/events, transfers, whispers.

| Route | Handler | What it does | DB / internal |
|-------|---------|--------------|----------------|
| GET `/canned-responses` | `list_canned_responses` | By agent_id/bot_id/category; returns categories. | `CannedResponse` |
| POST `/canned-responses` | `create_canned_response` | Creates CannedResponse (optional agent_id for personal). | `CannedResponse` |
| PUT `/canned-responses/{id}` | `update_canned_response` | Updates title, content, shortcut, category, is_active. | `CannedResponse` |
| DELETE `/canned-responses/{id}` | `delete_canned_response` | Deletes. | `CannedResponse` |
| POST `/canned-responses/{id}/use` | `use_canned_response` | Increments use_count. | `CannedResponse` |
| POST `/quality-ratings` | `create_quality_rating` | Creates QualityRating; updates agent avg_quality_score and total_ratings. | `QualityRating`, `HumanAgent` |
| GET `/quality-ratings` | `list_quality_ratings` | Filter by agent, conversation, min/max score. | `QualityRating` |
| GET `/quality-ratings/stats/{agent_id}` | `get_agent_quality_stats` | Count, avg score, sub-scores, distribution. | `QualityRating` |
| GET `/sla/config` | `get_sla_config` | Bot-specific or global SLAConfig. | `SLAConfig` |
| POST `/sla/config` | `create_or_update_sla_config` | Upsert SLAConfig. | `SLAConfig` |
| GET `/sla/events` | `list_sla_events` | Filter by agent, event_type, unacknowledged. | `SLAEvent` |
| POST `/sla/events/{id}/acknowledge` | `acknowledge_sla_event` | Sets acknowledged, acknowledged_by_id, acknowledged_at. | `SLAEvent` |
| GET `/sla/stats` | `get_sla_stats` | Breaches/warnings by sla_type and agent (last N days). | `SLAEvent` |
| POST `/transfers/{conversation_id}` | `request_transfer` | Creates AgentTransfer (pending) to to_agent_id. | `Conversation`, `HumanAgent`, `AgentTransfer` |
| GET `/transfers/pending` | `get_pending_transfers` | Transfers where to_agent_id = agent and status pending. | `AgentTransfer`; `selectinload` |
| POST `/transfers/{id}/accept` | `accept_transfer` | Marks transfer accepted; sets conversation.assigned_agent_id to to_agent_id; adds system message; marks completed. | `AgentTransfer`, `Conversation`, `Message` |
| POST `/transfers/{id}/decline` | `decline_transfer` | Sets status declined. | `AgentTransfer` |
| POST `/whisper/{conversation_id}` | `send_whisper` | Supervisor only; creates WhisperMessage from→to agent. | `WhisperMessage`, `HumanAgent` |
| GET `/whisper/{conversation_id}` | `get_whispers` | WhisperMessages to agent_id for conversation. | `WhisperMessage` |
| POST `/whisper/{id}/read` | `mark_whisper_read` | Sets is_read, read_at. | `WhisperMessage` |
| GET `/whisper/unread-count` | `get_unread_whisper_count` | Count unread whispers for agent. | `WhisperMessage` |

---

### 4.15 `/api/supervisor` – `routes/supervisor.py`

| Route | Handler | What it does | DB / internal |
|-------|---------|--------------|----------------|
| GET `/agents/live` | `get_live_agent_status` | All active agents with active_conversations, today_conversations, messages_today, pending_sla_issues; summary (total, available, busy, offline). | `HumanAgent`, `Conversation`, `Message`, `SLAEvent` |
| GET `/conversations/live` | `get_live_conversations` | Non-ended conversations in human control or escalating; handle_time/wait_time, last_message; in_queue vs active. | `Conversation`, `Message`; `selectinload` |
| GET `/queue/stats` | `get_queue_stats` | Pending count, avg/longest wait, today escalations/completed. | `EscalationQueue` |
| GET `/sla/dashboard` | `get_sla_dashboard` | Unacknowledged SLAEvent (breaches/warnings); today breaches by agent. | `SLAEvent`; `selectinload` |
| GET `/performance/summary` | `get_performance_summary` | Per agent (last N days): conversations, messages, avg rating, sla_breaches. | `HumanAgent`, `Conversation`, `Message`, `QualityRating`, `SLAEvent` |
| POST `/agents/{agent_id}/force-offline` | `force_agent_offline` | Supervisor/admin only; sets is_available False, current_status offline. | `HumanAgent` |
| POST `/conversations/{id}/reassign` | `reassign_conversation` | Supervisor only; sets assigned_agent_id to to_agent_id; adds system message; creates AgentTransfer (completed). | `Conversation`, `Message`, `AgentTransfer` |
| POST `/conversations/{id}/monitor` | `start_monitoring` | Supervisor only; returns full conversation with messages and whispers for live view. | `Conversation`, `Message`, `WhisperMessage`; `selectinload` |

---

### 4.16 WebSocket – `api/websocket.py`

| Endpoint | Handler | What it does | Connected to |
|----------|--------|--------------|--------------|
| WS `/chat/{session_id}` | `websocket_chat` | Accepts connection; loads or creates Conversation (bot_id from query/default); creates ConversationOrchestrator; optional greeting; on message: orchestrator.process_user_message → callback sends typing, state_change, assistant message; saves messages; if escalation, creates EscalationQueue and notifies agents via agent_manager. | `Conversation`, `Message`, `Bot`, `Lead`; `ConversationOrchestrator`; `app.core.orchestrator`; `agent_manager` |
| WS `/agent/{agent_id}` | `websocket_agent` | Agent connection; on escalation/message/whisper/transfer/SLA: relay to agent. | `AgentConnectionManager`; agent_dashboard logic |
| WS `/crawl-progress/{source_id}` | `websocket_crawl_progress` | Accepts connection; CrawlProgressManager sends progress for that source_id. | `CrawlProgressManager` |

Orchestrator (from `app.core.orchestrator`): uses state_machine (`app.core.state_machine`), tools (`app.core.tools`), LLM (`app.llm.factory`), RAG (`app.rag.retriever.get_context_for_query`, `check_knowledge_exists`), and can create EscalationQueue and notify agents.

---

## 5. Overall Project Summary and Future Enhancements

### 5.1 Summary

The **AI Voice Assistant** is a full-stack platform for:

- **AI-led conversations** over chat (WebSocket) and voice (browser via LiveKit, phone via Twilio), with RAG over custom knowledge bases and configurable bots (prompts, model, temperature).
- **Lead capture and qualification** (leads table, optional qualification flow and booking via Calendly).
- **Outbound AI calls** to leads (Twilio + same voice pipeline).
- **Human escalation** for chat (queue, take/pass control, agent messages) and voice (Twilio conference).
- **Agent and supervisor tooling**: canned responses, quality ratings, SLA config and events, transfers, whisper messages, live monitoring, reassignment, force-offline.

**Stack:** FastAPI (async), SQLAlchemy (async), PostgreSQL or SQLite; OpenAI (LLM + embeddings), Deepgram (STT), ElevenLabs (TTS), LiveKit (WebRTC), Twilio (PSTN), Calendly; Next.js frontend.

### 5.2 Possible Future Enhancements

- **ConversationChannel**: Add `INBOUND` (or map inbound calls to `VOICE_PHONE`) so Twilio inbound flow matches the schema.
- **Auth**: Replace simple SHA256 with bcrypt and proper session/JWT for agent and admin.
- **Multi-tenant / white-label**: Tenant id on bots, KBs, agents; scoped APIs and UI.
- **More LLM providers**: Use existing LLM abstraction to add Anthropic, Google, or local models.
- **Real-time SLA**: Emit SLA warnings/breaches as they occur (e.g. WebSocket or background checker) and show in agent/supervisor UIs.
- **Recording storage**: Persist Twilio recording URL or file in `call_recordings` and link from conversation; optional transcription job.
- **Agent groups / skills**: Route escalations by skill or group; supervisor assigns agents to groups.
- **Analytics**: Dashboards for conversion funnel, response times, escalation reasons, and agent performance over time.
- **Omnichannel**: Same conversation engine for SMS, WhatsApp, or other channels via adapters.
- **Fine-tuning pipeline**: Export approved FineTuneEntry to OpenAI (or other) fine-tuning API and track model version per bot.

---


