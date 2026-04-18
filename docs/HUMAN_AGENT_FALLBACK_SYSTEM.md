# Human Agent Fallback System

This document describes the Human Agent Fallback System that allows real human agents to take over conversations from AI bots when needed.

## Overview

The system enables:
1. **Agent Configuration** - Create and manage human agents, assign them to specific bots
2. **Chat Takeover** - Agents can take control of text conversations from AI
3. **Voice Escalation** - Voice calls can be transferred to agent phone numbers via Twilio conference
4. **Bi-directional Handoff** - Agents can pass control back to AI with context preservation

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                         User Interface                          │
│  ┌──────────────┐  ┌──────────────┐  ┌────────────────────────┐ │
│  │  Chat Widget │  │  Phone Call  │  │   Voice (Browser)      │ │
│  └──────┬───────┘  └──────┬───────┘  └───────────┬────────────┘ │
└─────────┼─────────────────┼──────────────────────┼──────────────┘
          │                 │                      │
          ▼                 ▼                      ▼
┌─────────────────────────────────────────────────────────────────┐
│                      WebSocket / Twilio                          │
│  ┌──────────────┐  ┌──────────────┐  ┌────────────────────────┐ │
│  │ /ws/chat/:id │  │ Twilio Media │  │   /ws/browser-voice    │ │
│  └──────┬───────┘  └──────┬───────┘  └───────────┬────────────┘ │
└─────────┼─────────────────┼──────────────────────┼──────────────┘
          │                 │                      │
          ▼                 ▼                      ▼
┌─────────────────────────────────────────────────────────────────┐
│                  Conversation Orchestrator                       │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │                    Control Mode Router                    │   │
│  │  ┌─────────┐  ┌─────────┐  ┌─────────┐                   │   │
│  │  │   AI    │  │  Human  │  │ Hybrid  │                   │   │
│  │  └────┬────┘  └────┬────┘  └────┬────┘                   │   │
│  └───────┼────────────┼────────────┼────────────────────────┘   │
└──────────┼────────────┼────────────┼────────────────────────────┘
           │            │            │
           ▼            ▼            ▼
┌──────────────────┐ ┌──────────────────┐ ┌───────────────────────┐
│    LLM / RAG     │ │  Agent WebSocket │ │       Both            │
│                  │ │  /ws/agent/:id   │ │                       │
└──────────────────┘ └──────────────────┘ └───────────────────────┘
```

## Database Schema

### HumanAgent

Stores information about human support agents.

```python
class HumanAgent(Base):
    __tablename__ = "human_agents"
    
    id = Column(String(36), primary_key=True)
    name = Column(String(255), nullable=False)
    email = Column(String(255), unique=True, nullable=False)
    phone_number = Column(String(50))          # For voice transfers
    password_hash = Column(String(255))        # For agent login
    is_active = Column(Boolean, default=True)  # Account enabled
    is_available = Column(Boolean, default=False)  # Currently online
    total_conversations = Column(Integer, default=0)
    avg_response_time_seconds = Column(Integer)
    created_at = Column(DateTime)
    last_active_at = Column(DateTime)
```

### AgentSession

Tracks agent WebSocket connections.

```python
class AgentSession(Base):
    __tablename__ = "agent_sessions"
    
    id = Column(String(36), primary_key=True)
    agent_id = Column(String(36), ForeignKey("human_agents.id"))
    session_id = Column(String(255))           # WebSocket session ID
    is_active = Column(Boolean, default=True)
    active_conversation_ids = Column(JSON)     # List of conversation IDs
    connected_at = Column(DateTime)
    last_seen = Column(DateTime)
```

### EscalationQueue

Queue for conversations waiting for human assistance.

```python
class EscalationQueue(Base):
    __tablename__ = "escalation_queue"
    
    id = Column(String(36), primary_key=True)
    conversation_id = Column(String(36), ForeignKey("conversations.id"))
    bot_id = Column(String(36), ForeignKey("bots.id"))
    priority = Column(Integer, default=0)      # Higher = more urgent
    reason = Column(Text)                      # Why escalated
    status = Column(String(20))                # pending, assigned, completed
    assigned_agent_id = Column(String(36))
    created_at = Column(DateTime)
    assigned_at = Column(DateTime)
```

### Bot (Updated Fields)

Added escalation configuration to bots.

```python
# New fields on Bot model
escalation_enabled = Column(Boolean, default=True)
escalation_phone_number = Column(String(50))   # For voice transfers
escalation_mode = Column(String(50))           # round_robin, first_available, specific_agent, broadcast
auto_escalate_on_failure = Column(Boolean)     # Auto-escalate when AI fails
escalation_timeout_seconds = Column(Integer, default=300)
```

### Conversation (Updated Fields)

Added agent control tracking.

```python
# New fields on Conversation model
assigned_agent_id = Column(String(36), ForeignKey("human_agents.id"))
control_mode = Column(String(20), default="ai")  # ai, human, hybrid
agent_joined_at = Column(DateTime)
agent_left_at = Column(DateTime)
agent_messages_count = Column(Integer, default=0)
```

### Junction Table: bot_agents

Links bots to their assigned human agents.

```python
bot_agents = Table(
    'bot_agents',
    Base.metadata,
    Column('bot_id', String(36), ForeignKey('bots.id'), primary_key=True),
    Column('agent_id', String(36), ForeignKey('human_agents.id'), primary_key=True),
    Column('is_primary', Boolean, default=False),  # Primary agent for voice calls
    Column('created_at', DateTime)
)
```

## API Endpoints

### Agent Management API (`/api/agents`)

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/agents` | List all human agents |
| POST | `/api/agents` | Create a new agent |
| GET | `/api/agents/{id}` | Get agent details |
| PUT | `/api/agents/{id}` | Update agent |
| DELETE | `/api/agents/{id}` | Delete agent |
| GET | `/api/agents/{id}/bots` | Get bots assigned to agent |
| POST | `/api/agents/{id}/bots` | Assign bots to agent |
| GET | `/api/agents/{id}/conversations` | Get agent's conversations |
| GET | `/api/agents/by-bot/{bot_id}` | Get agents assigned to a bot |
| POST | `/api/agents/by-bot/{bot_id}` | Assign agents to a bot |
| PUT | `/api/agents/by-bot/{bot_id}/escalation-config` | Update bot escalation settings |
| GET | `/api/agents/stats/overview` | Get agent statistics |

### Agent Dashboard API (`/api/agent`)

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/agent/login` | Agent authentication |
| POST | `/api/agent/status/{agent_id}` | Update agent availability |
| GET | `/api/agent/queue` | Get pending escalations for agent |
| GET | `/api/agent/active` | Get agent's active conversations |
| POST | `/api/agent/conversations/{id}/take-control` | Take control from AI |
| POST | `/api/agent/conversations/{id}/pass-control` | Pass control back to AI |
| POST | `/api/agent/conversations/{id}/message` | Send message as agent |
| GET | `/api/agent/conversations/{id}/history` | Get conversation history |
| POST | `/api/agent/conversations/{id}/ai-suggestion` | Get AI response suggestion |
| POST | `/api/agent/escalate/{conversation_id}` | Create escalation request |

### Twilio Voice Escalation (`/api/twilio`)

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/twilio/escalate/{conversation_id}` | Create conference and dial agent |
| POST | `/api/twilio/agent-join/{conversation_id}` | Agent joins conference |
| POST | `/api/twilio/conference-status/{conversation_id}` | Conference status webhook |
| POST | `/api/twilio/agent-status/{conversation_id}` | Agent call status webhook |
| POST | `/api/twilio/transfer/{conversation_id}` | Cold transfer call |

## WebSocket Endpoints

### Agent WebSocket (`/ws/agent/{agent_id}`)

Enables real-time communication for agents.

**Incoming Messages (from agent):**

```json
// Send message
{ "type": "message", "conversation_id": "...", "content": "..." }

// Take control
{ "type": "take_control", "conversation_id": "...", "user_session_id": "..." }

// Pass control
{ "type": "pass_control", "conversation_id": "...", "summary": "..." }

// Typing indicator
{ "type": "typing", "conversation_id": "..." }

// Keep-alive
{ "type": "ping" }
```

**Outgoing Messages (to agent):**

```json
// New escalation
{ "type": "escalation", "conversation_id": "...", "reason": "...", "timestamp": "..." }

// User message
{ "type": "user_message", "conversation_id": "...", "message": {...} }

// Confirmation
{ "type": "message_sent", "message": {...} }
{ "type": "control_taken", "conversation": {...} }
{ "type": "control_passed", "conversation_id": "..." }

// Status
{ "type": "connected", "agent_id": "...", "agent_name": "..." }
{ "type": "pong" }
{ "type": "error", "message": "..." }
```

### Chat WebSocket Updates (`/ws/chat/{session_id}`)

The chat WebSocket now routes messages based on `control_mode`:

- **AI mode**: Messages processed by LLM/RAG
- **Human mode**: Messages forwarded to assigned agent
- **Hybrid mode**: Messages go to both AI and agent

## Frontend Components

### Admin Panel

**Agent Management Page** (`/admin/agents`)
- List all agents with status indicators
- Create/edit/delete agents
- Assign agents to bots
- View agent statistics

**Bot Escalation Settings** (in `/admin/bots`)
- Enable/disable escalation per bot
- Configure voice escalation phone number
- Select escalation mode (first available, round robin, broadcast, specific agent)
- Toggle auto-escalate on AI failure
- Set escalation timeout
- Assign agents with primary agent selection

### Agent Portal

**Login** (`/agent/login`)
- Email/password authentication
- Redirects to queue on success

**Layout** (`/agent/*`)
- Availability toggle (Go Available/Go Away)
- Queue badge with pending count
- Active conversations badge

**Escalation Queue** (`/agent/queue`)
- List of pending escalations
- Preview recent messages
- "Take Control" button
- Priority indicators

**Active Conversations** (`/agent/active`)
- List of conversations agent is handling
- Unread message indicators
- Last message preview
- Quick navigation to chat

**Chat Interface** (`/agent/chat/[id]`)
- Full message history
- Real-time message updates via WebSocket
- Send messages as agent
- AI suggestion feature (get LLM-generated response suggestions)
- "Pass to AI" with optional summary
- Typing indicators

## Escalation Flows

### Chat Escalation Flow

```
1. AI detects escalation trigger (keywords, confidence, tool call)
2. Conversation state changes to ESCALATING
3. Entry created in EscalationQueue
4. Available agents for bot are notified via WebSocket
5. Agent clicks "Take Control" in queue
   └─> API: POST /api/agent/conversations/{id}/take-control
6. control_mode switches to "human"
7. User sees "Connected to [Agent Name]" system message
8. Agent can chat directly with user via WebSocket
9. Agent clicks "Pass to AI" when done
   └─> API: POST /api/agent/conversations/{id}/pass-control
10. System adds context message for AI with summary
11. AI continues conversation with full context
```

### Voice Escalation Flow

```
1. AI detects escalation trigger during call
2. TwiML returns conference join instruction
   └─> API: POST /api/twilio/escalate/{conversation_id}
3. Caller placed in Twilio conference with hold music
4. System dials agent's phone number
5. Agent answers and presses key to join
   └─> API: POST /api/twilio/agent-join/{conversation_id}
6. Agent joins conference with caller
7. Optional: Whisper message provides context
8. Call ends, recording saved for fine-tuning
```

## Control Modes

| Mode | Description | Message Routing |
|------|-------------|-----------------|
| `ai` | AI bot handles conversation | Messages → LLM/RAG |
| `human` | Human agent in control | Messages → Agent WebSocket |
| `hybrid` | Both can respond | Messages → Both AI and Agent |

## Configuration Options

### Escalation Modes

| Mode | Description |
|------|-------------|
| `first_available` | Assign to first available agent |
| `round_robin` | Distribute evenly among agents |
| `broadcast` | Notify all agents, first to take gets it |
| `specific_agent` | Always assign to primary agent |

### Bot Settings

```python
escalation_enabled = True           # Enable/disable escalation
escalation_phone_number = "+1..."   # For voice transfers
escalation_mode = "first_available" # Assignment strategy
auto_escalate_on_failure = False    # Auto-escalate when AI fails
escalation_timeout_seconds = 300    # Queue timeout
```

## File Structure

```
backend/
├── app/
│   ├── models/
│   │   ├── agent.py              # HumanAgent, AgentSession, EscalationQueue
│   │   ├── bot.py                # Updated with escalation fields
│   │   ├── conversation.py       # Updated with agent fields
│   │   └── __init__.py           # Exports new models
│   ├── api/
│   │   ├── routes/
│   │   │   ├── agents.py         # Agent CRUD API
│   │   │   ├── agent_dashboard.py # Agent dashboard API
│   │   │   └── twilio_webhooks.py # Voice escalation endpoints
│   │   └── websocket.py          # Agent WebSocket + control mode routing
│   └── main.py                   # Router registration

frontend/
├── src/app/
│   ├── admin/
│   │   ├── agents/
│   │   │   └── page.tsx          # Agent management
│   │   ├── bots/
│   │   │   └── page.tsx          # Updated with escalation modal
│   │   └── layout.tsx            # Added agents nav item
│   ├── agent/
│   │   ├── layout.tsx            # Agent portal layout
│   │   ├── login/
│   │   │   └── page.tsx          # Agent login
│   │   ├── queue/
│   │   │   └── page.tsx          # Escalation queue
│   │   ├── active/
│   │   │   └── page.tsx          # Active conversations
│   │   └── chat/
│   │       └── [id]/
│   │           └── page.tsx      # Chat interface with whispers, transfers
│   └── supervisor/
│       ├── layout.tsx            # Supervisor dashboard layout
│       ├── page.tsx              # Overview with real-time metrics
│       ├── agents/
│       │   └── page.tsx          # Live agent monitoring
│       ├── conversations/
│       │   └── page.tsx          # Live conversation view, reassign, whisper
│       ├── sla/
│       │   └── page.tsx          # SLA dashboard and configuration
│       └── quality/
│           └── page.tsx          # Quality ratings and leaderboard
```

## Security Considerations

1. **Agent Authentication**: Simple password hashing (should use bcrypt in production)
2. **Session Management**: Agent sessions tracked in database
3. **Authorization**: Agents can only access conversations assigned to their bots
4. **WebSocket Security**: Agent ID verified on connection
5. **Role-Based Access**: Supervisors have elevated permissions for whispers and reassignment

---

# Extended Features

## Canned Responses

Pre-written responses for common questions that agents can quickly insert.

### Database Model

```python
class CannedResponse(Base):
    __tablename__ = "canned_responses"
    
    id = Column(String(36), primary_key=True)
    bot_id = Column(String(36))       # Null = global
    agent_id = Column(String(36))     # Personal responses
    title = Column(String(255))       # Short name
    shortcut = Column(String(50))     # e.g., "/greeting"
    content = Column(Text)
    category = Column(String(100))
    use_count = Column(Integer)
    is_active = Column(Boolean)
```

### API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/agent-features/canned-responses` | List canned responses |
| POST | `/api/agent-features/canned-responses` | Create response |
| PUT | `/api/agent-features/canned-responses/{id}` | Update response |
| DELETE | `/api/agent-features/canned-responses/{id}` | Delete response |
| POST | `/api/agent-features/canned-responses/{id}/use` | Track usage |

---

## SLA Tracking

Monitor and enforce service level agreements for response times.

### Database Models

```python
class SLAConfig(Base):
    __tablename__ = "sla_configs"
    
    id = Column(String(36), primary_key=True)
    bot_id = Column(String(36))                    # Null = global
    first_response_threshold = Column(Integer)     # seconds
    resolution_threshold = Column(Integer)
    message_response_threshold = Column(Integer)
    high_priority_first_response = Column(Integer)
    high_priority_resolution = Column(Integer)
    alert_at_percentage = Column(Integer)          # 80 = alert at 80%

class SLAEvent(Base):
    __tablename__ = "sla_events"
    
    id = Column(String(36), primary_key=True)
    conversation_id = Column(String(36))
    agent_id = Column(String(36))
    event_type = Column(String(50))     # warning, breach
    sla_type = Column(String(50))       # first_response, resolution, message_response
    threshold_seconds = Column(Integer)
    actual_seconds = Column(Integer)
    acknowledged = Column(Boolean)
```

### API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/agent-features/sla/config` | Get SLA configuration |
| POST | `/api/agent-features/sla/config` | Create/update config |
| GET | `/api/agent-features/sla/events` | List SLA events |
| POST | `/api/agent-features/sla/events/{id}/acknowledge` | Acknowledge event |
| GET | `/api/agent-features/sla/stats` | Get SLA statistics |

---

## Supervisor Dashboard

Real-time monitoring and management of all agents.

### Features

- **Live Agent Status**: See all agents' online status, active conversations
- **Live Conversations**: View all active and queued conversations
- **SLA Dashboard**: Monitor breaches and warnings in real-time
- **Queue Statistics**: Average wait time, longest wait, throughput
- **Performance Leaderboard**: Agent rankings by conversations, ratings
- **Supervisor Actions**:
  - Force agent offline
  - Reassign conversations
  - Send whisper messages

### API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/supervisor/agents/live` | Real-time agent status |
| GET | `/api/supervisor/conversations/live` | Active conversations |
| GET | `/api/supervisor/queue/stats` | Queue statistics |
| GET | `/api/supervisor/sla/dashboard` | SLA dashboard |
| GET | `/api/supervisor/performance/summary` | Performance metrics |
| POST | `/api/supervisor/agents/{id}/force-offline` | Force offline |
| POST | `/api/supervisor/conversations/{id}/reassign` | Reassign conversation |
| POST | `/api/supervisor/conversations/{id}/monitor` | Start monitoring |

---

## Quality Scoring

Rate agent interactions for training and performance tracking.

### Database Model

```python
class QualityRating(Base):
    __tablename__ = "quality_ratings"
    
    id = Column(String(36), primary_key=True)
    conversation_id = Column(String(36))
    agent_id = Column(String(36))
    rated_by_id = Column(String(36))    # Supervisor who rated
    score = Column(Integer)              # 1-5
    professionalism_score = Column(Integer)
    resolution_score = Column(Integer)
    response_quality_score = Column(Integer)
    feedback = Column(Text)
    tags = Column(JSON)
    rated_by_customer = Column(Boolean)
```

### API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/agent-features/quality-ratings` | Create rating |
| GET | `/api/agent-features/quality-ratings` | List ratings |
| GET | `/api/agent-features/quality-ratings/stats/{agent_id}` | Agent stats |

---

## Agent Transfers

Hand off conversations between human agents.

### Database Model

```python
class AgentTransfer(Base):
    __tablename__ = "agent_transfers"
    
    id = Column(String(36), primary_key=True)
    conversation_id = Column(String(36))
    from_agent_id = Column(String(36))
    to_agent_id = Column(String(36))
    reason = Column(Text)
    notes = Column(Text)
    status = Column(String(20))   # pending, accepted, declined, completed
```

### API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/agent-features/transfers/{conversation_id}` | Request transfer |
| GET | `/api/agent-features/transfers/pending` | Get pending transfers |
| POST | `/api/agent-features/transfers/{id}/accept` | Accept transfer |
| POST | `/api/agent-features/transfers/{id}/decline` | Decline transfer |

### Transfer Flow

1. Agent A clicks "Transfer" in chat interface
2. Selects target agent and provides reason
3. Agent B receives transfer notification
4. Agent B accepts or declines
5. If accepted, conversation reassigned and Agent B can continue

---

## Whisper Mode

Supervisors can send private messages to agents during conversations.

### Database Model

```python
class WhisperMessage(Base):
    __tablename__ = "whisper_messages"
    
    id = Column(String(36), primary_key=True)
    conversation_id = Column(String(36))
    from_agent_id = Column(String(36))   # Supervisor
    to_agent_id = Column(String(36))     # Agent
    content = Column(Text)
    is_read = Column(Boolean)
    read_at = Column(DateTime)
```

### API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/agent-features/whisper/{conversation_id}` | Send whisper |
| GET | `/api/agent-features/whisper/{conversation_id}` | Get whispers |
| POST | `/api/agent-features/whisper/{id}/read` | Mark as read |
| GET | `/api/agent-features/whisper/unread-count` | Unread count |

### Whisper Flow

1. Supervisor monitors a conversation in real-time
2. Supervisor types a whisper message
3. Message sent via WebSocket to agent
4. Agent sees whisper in a separate panel (not visible to customer)
5. Agent can use the suggestion to respond

---

## Future Enhancements

1. **Agent Groups**: Team-based routing
2. **Screen Sharing**: Visual support capabilities
3. **Cobrowsing**: Shared browser sessions
4. **Knowledge Base Search**: Agents search KB while chatting
5. **Sentiment Analysis**: Automatic detection of frustrated customers
6. **Auto-Assign on Breach**: Escalate when SLA threshold exceeded
7. **Shift Scheduling**: Agent work schedules
8. **Skills-Based Routing**: Match issues to agent expertise
