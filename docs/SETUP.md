# Setup Guide

This guide covers detailed setup and configuration for the AI Voice Agent platform.

## Prerequisites

### Required Software

1. **Docker Desktop** (recommended)
   - Download from https://www.docker.com/products/docker-desktop
   - Required for running all services locally

2. **Node.js 18+** (for frontend development)
   - Download from https://nodejs.org/

3. **Python 3.11+** (for backend development)
   - Download from https://www.python.org/

### Required API Keys

| Service | Purpose | Sign Up |
|---------|---------|---------|
| OpenAI | LLM & Embeddings | https://platform.openai.com/ |
| Deepgram | Speech-to-Text | https://deepgram.com/ |
| ElevenLabs | Text-to-Speech | https://elevenlabs.io/ |
| Twilio | Phone Calls | https://www.twilio.com/ |
| Calendly | Appointment Booking | https://calendly.com/ |

## Step-by-Step Setup

### 1. Clone the Repository

```bash
git clone <repository-url>
cd "AI Voice Agent"
```

### 2. Environment Configuration

```bash
# Copy the example environment file
cp .env.example .env
```

Edit `.env` with your configuration:

```env
# Database (defaults work for Docker)
POSTGRES_USER=aivoice
POSTGRES_PASSWORD=aivoice123
POSTGRES_DB=aivoice

# OpenAI - REQUIRED
OPENAI_API_KEY=sk-your-key-here

# Voice Services - Required for voice features
DEEPGRAM_API_KEY=your-deepgram-key
ELEVENLABS_API_KEY=your-elevenlabs-key

# Twilio - Required for phone calls
TWILIO_ACCOUNT_SID=AC...
TWILIO_AUTH_TOKEN=your-token
TWILIO_PHONE_NUMBER=+1234567890

# Calendly - Required for booking
CALENDLY_API_KEY=your-calendly-key

# Email - Required for call notes
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=your-email@gmail.com
SMTP_PASSWORD=your-app-password
FROM_EMAIL=noreply@yourcompany.com

# Manager for escalations
MANAGER_PHONE_NUMBER=+1234567890
MANAGER_EMAIL=manager@yourcompany.com
```

### 3. Start with Docker

```bash
# Start all services
docker-compose up -d

# View logs
docker-compose logs -f

# Stop services
docker-compose down
```

### 4. Verify Installation

1. **Backend API**: http://localhost:8000/docs
2. **Frontend**: http://localhost:3000
3. **MinIO Console**: http://localhost:9001 (minioadmin/minioadmin123)

## Service Configuration

### OpenAI Setup

1. Create an account at https://platform.openai.com/
2. Go to API Keys and create a new key
3. Add to `.env` as `OPENAI_API_KEY`
4. Ensure you have credits/billing set up

### Deepgram Setup (Speech-to-Text)

1. Create an account at https://console.deepgram.com/
2. Go to API Keys and create a new key
3. Add to `.env` as `DEEPGRAM_API_KEY`
4. Choose "Nova-2" model for best results

### ElevenLabs Setup (Text-to-Speech)

1. Create an account at https://elevenlabs.io/
2. Go to Profile → API Key
3. Add to `.env` as `ELEVENLABS_API_KEY`
4. Choose a voice from the Voice Library
5. Copy Voice ID to `ELEVENLABS_VOICE_ID`

### Twilio Setup (Phone Calls)

1. Create an account at https://www.twilio.com/
2. Get a phone number
3. Find your Account SID and Auth Token in Console
4. Add to `.env`:
   - `TWILIO_ACCOUNT_SID`
   - `TWILIO_AUTH_TOKEN`
   - `TWILIO_PHONE_NUMBER`

For testing:
- Use Twilio's test credentials
- Add verified caller IDs in Console

### Calendly Setup (Booking)

1. Create an account at https://calendly.com/
2. Create an event type
3. Go to Integrations → API & Webhooks
4. Generate a personal access token
5. Add to `.env` as `CALENDLY_API_KEY`

### Email Setup (SMTP)

For Gmail:
1. Enable 2FA on your Google account
2. Generate an App Password
3. Use the app password as `SMTP_PASSWORD`

For other providers:
- Update `SMTP_HOST` and `SMTP_PORT` accordingly

## Local Development

### Backend

```bash
cd backend

# Create virtual environment
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Run development server
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# Run tests
pytest
```

### Frontend

```bash
cd frontend

# Install dependencies
npm install

# Run development server
npm run dev

# Build for production
npm run build
```

## Troubleshooting

### Docker Issues

```bash
# Reset Docker volumes (WARNING: deletes data)
docker-compose down -v
docker-compose up -d
```

### Database Connection

```bash
# Check PostgreSQL is running
docker-compose ps postgres

# Connect to database
docker-compose exec postgres psql -U aivoice
```

### API Key Errors

- Verify keys are correct in `.env`
- Check API quotas/limits
- Ensure billing is set up for paid services

### Voice Not Working

1. Check browser console for errors
2. Allow microphone permission
3. Verify Deepgram and ElevenLabs keys
4. Check LiveKit is running: `docker-compose ps livekit`

## Production Deployment

For production:

1. Use managed databases (RDS, Cloud SQL)
2. Deploy backend on container service (ECS, Cloud Run)
3. Deploy frontend on Vercel/Netlify
4. Use secrets manager for API keys
5. Set up SSL/HTTPS
6. Configure proper CORS origins
7. Enable logging and monitoring

See `docs/PRODUCTION.md` for detailed production guide.
