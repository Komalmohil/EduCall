# AI Voice + Chat Admissions Counseling Platform

An AI-powered conversational platform for handling website chat, voice calls, student admissions counseling, appointment booking, and human escalation.

## Features

- **Website Chat Widget** - Embeddable floating chat with real-time AI responses
- **Click-to-Call** - Browser-based voice calling with WebRTC
- **RAG Knowledge Base** - Upload PDFs, docs, and websites for AI to learn from
- **Admissions Intake Qualification** - Automated question flow to qualify prospective students
- **Appointment Booking** - Schedule counselor calls / campus visits
- **Outbound AI Calls** - Automated calls to new inquiries via Twilio/Bolna
- **Human Escalation** - Transfer to managers with conference bridging
- **Call Notes** - AI-generated summaries sent via email
- **Admin Console** - Full management dashboard

## Architecture

```
┌─────────────────┐     ┌─────────────────┐     ┌─────────────────┐
│   Next.js UI    │────▶│  FastAPI Backend │────▶│   PostgreSQL    │
│  (Chat Widget)  │     │   (AI Engine)    │     │   (pgvector)    │
└─────────────────┘     └─────────────────┘     └─────────────────┘
        │                       │
        │                       ├──────────▶ Redis (Queue)
        │                       │
        ▼                       ├──────────▶ MinIO (Storage)
┌─────────────────┐             │
│    LiveKit      │◀────────────┤
│   (WebRTC)      │             │
└─────────────────┘             │
                                ├──────────▶ OpenAI (LLM)
                                │
                                ├──────────▶ Deepgram (STT)
                                │
                                ├──────────▶ ElevenLabs (TTS)
                                │
                                ├──────────▶ Twilio (PSTN)
                                │
                                └──────────▶ Calendly (Booking)
```

## Quick Start

### Prerequisites

- Node.js 18+ (for local frontend development)
- Python 3.11+ (for local backend development)

### 1. Clone and Setup

```bash
cd "AI Voice Agent"

# Copy environment template
cp .env.example .env

# Edit .env and add your API keys
```

### 2. Configure API Keys

Edit `.env` and add your API keys:

```env
# Required for basic functionality
OPENAI_API_KEY=sk-your-openai-key

# Required for voice features
DEEPGRAM_API_KEY=your-deepgram-key
ELEVENLABS_API_KEY=your-elevenlabs-key

# Required for phone calls
TWILIO_ACCOUNT_SID=your-twilio-sid
TWILIO_AUTH_TOKEN=your-twilio-token
TWILIO_PHONE_NUMBER=+1234567890

# Required for booking
CALENDLY_API_KEY=your-calendly-key

# Required for call notes email
SMTP_HOST=smtp.gmail.com
SMTP_USER=your-email@gmail.com
SMTP_PASSWORD=your-app-password
```

### 3. Start Services

```bash
## Start your infra services (PostgreSQL/Redis/MinIO/LiveKit) separately,
## then run backend + frontend locally.
```

This project no longer includes container configuration files; run services locally.

### 4. Access the Application

- **Website**: http://localhost:3000
- **Admin Console**: http://localhost:3000/admin
- **Test Admissions Form**: http://localhost:3000/test-form
- **API Docs**: http://localhost:8000/docs
- **MinIO Console**: http://localhost:9001

## Testing the System

### 1. Upload Knowledge Base

1. Go to Admin Console → Knowledge Base
2. Upload PDF/DOCX/TXT files
3. Wait for processing to complete
4. Test search functionality

### 2. Test Chat Widget

1. Go to the main website
2. Click the chat bubble
3. Ask questions about your uploaded content
4. Test the voice call button

### 3. Test Lead Flow

1. Go to Test Lead Form
2. Fill in test contact details
3. Submit the form
4. Check Admin Console → Leads

### 4. Test Outbound Calling

1. Create a test lead with your phone number
2. Go to Admin Console → Leads
3. Click "Call Now" on the lead
4. Receive the AI call

## Development

### Backend Development

```bash
cd backend

# Create virtual environment
python -m venv venv
source venv/bin/activate  # or `venv\Scripts\activate` on Windows

# Install dependencies
pip install -r requirements.txt

# Run development server
uvicorn app.main:app --reload
```

### Frontend Development

```bash
cd frontend

# Install dependencies
npm install

# Run development server
npm run dev
```

## API Endpoints

### Leads
- `POST /api/leads` - Create a new lead
- `GET /api/leads` - List leads
- `GET /api/leads/{id}` - Get lead details
- `PATCH /api/leads/{id}` - Update lead

### Calls
- `POST /api/calls/outbound` - Initiate outbound call
- `POST /api/calls/escalate` - Escalate to human
- `GET /api/calls` - List conversations

### Knowledge Base
- `POST /api/kb/sources` - Upload document
- `GET /api/kb/sources` - List sources
- `DELETE /api/kb/sources/{id}` - Delete source
- `POST /api/kb/search` - Search knowledge base

### Scheduling
- `GET /api/schedule/availability` - Get available slots
- `POST /api/schedule/book` - Book appointment

### WebSocket
- `WS /ws/chat/{session_id}` - Real-time chat
- `WS /ws/voice/{session_id}` - Voice signaling

## Configuration

### Environment Variables

| Variable | Description | Required |
|----------|-------------|----------|
| `OPENAI_API_KEY` | OpenAI API key for LLM and embeddings | Yes |
| `DEEPGRAM_API_KEY` | Deepgram API key for speech-to-text | For voice |
| `ELEVENLABS_API_KEY` | ElevenLabs API key for text-to-speech | For voice |
| `TWILIO_ACCOUNT_SID` | Twilio account SID | For calls |
| `TWILIO_AUTH_TOKEN` | Twilio auth token | For calls |
| `TWILIO_PHONE_NUMBER` | Twilio phone number | For calls |
| `CALENDLY_API_KEY` | Calendly API key | For booking |
| `SMTP_*` | SMTP settings for email | For notes |

### Swapping LLM Provider

The system uses an abstraction layer for LLM providers. To switch from OpenAI:

1. Implement new provider in `backend/app/llm/`
2. Add to factory in `backend/app/llm/factory.py`
3. Update environment variables

Example for Anthropic:
```python
# backend/app/llm/anthropic_provider.py
class AnthropicProvider(LLMProvider):
    # ... implementation
```

## Project Structure

```
AI Voice Agent/
├── .env.example
├── backend/
│   ├── requirements.txt
│   └── app/
│       ├── main.py
│       ├── config.py
│       ├── api/routes/
│       ├── core/           # Conversation engine
│       ├── llm/            # LLM abstraction
│       ├── rag/            # Knowledge retrieval
│       ├── voice/          # Voice pipeline
│       ├── telephony/      # Twilio integration
│       ├── integrations/   # Calendly, email
│       └── models/         # Database models
└── frontend/
    ├── package.json
    └── src/
        ├── app/
        │   ├── page.tsx
        │   ├── admin/
        │   └── test-form/
        ├── components/
        │   └── widget/
        └── lib/
```

## Troubleshooting

### Database Connection Issues
```bash
# Ensure MongoDB Atlas is reachable and MONGODB_URI/MONGODB_DB are correct
```

### Voice Not Working
1. Ensure Deepgram and ElevenLabs keys are set
2. Check browser microphone permissions
3. Verify LiveKit is running

### Chat Not Connecting
1. Check backend is running
2. Verify WebSocket connection in browser console
3. Check CORS settings if using custom domain

### Knowledge Base Not Indexing
1. Ensure OpenAI API key is valid
2. Check document format (PDF, DOCX, TXT, MD)
3. View backend logs

## Production Deployment

For production deployment:

1. Use proper secrets management (not `.env` files)
2. Configure HTTPS with SSL certificates
3. Set up proper database backups
4. Configure rate limiting
5. Set `APP_ENV=production` and `DEBUG=false`
6. Use production-grade SMTP service
7. Configure monitoring and logging

## License

MIT License - See LICENSE file for details.
