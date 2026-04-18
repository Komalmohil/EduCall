"""Chat logs and call recordings API routes."""

from datetime import datetime
from typing import Optional, List, Set

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select, func, or_, exists
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.database import get_db
from app.models.conversation import Conversation, Message, ConversationChannel
from app.models.bot import CallRecording, TranscriptionStatus
from app.models.lead import Lead
from app.config import settings
from app.api.deps import require_admin_id
from app.utils.twilio_credentials import resolve_twilio_credentials

router = APIRouter()

# User-friendly labels for conversation state (why e.g. "qualifying" appears)
STATE_LABELS = {
    "greeting": "Greeting",
    "answering": "Answering questions",
    "qualifying": "Qualifying (bot asking booking-related questions)",
    "booking": "Booking",
    "confirmed": "Confirmed",
    "escalating": "Escalating to human",
    "listening": "With human agent",
    "ended": "Ended",
}


def _state_label(state_value: Optional[str]) -> Optional[str]:
    if not state_value:
        return None
    return STATE_LABELS.get(str(state_value).lower(), state_value.replace("_", " ").title())


# ============ Request/Response Models ============

class ConversationFilters(BaseModel):
    """Filters for listing conversations."""
    channel: Optional[str] = None
    bot_id: Optional[str] = None
    has_recording: Optional[bool] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None


# ============ Chat Logs Endpoints ============

@router.get("/conversations")
async def list_conversations(
    skip: int = 0,
    limit: int = 50,
    channel: Optional[str] = None,
    bot_id: Optional[str] = None,
    search: Optional[str] = None,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """List conversations for current admin. Optional filters by channel, bot, search."""
    # Normalize channel: "all" or empty means no channel filter
    channel_enum: Optional[ConversationChannel] = None
    if channel and str(channel).strip().lower() != "all":
        try:
            channel_enum = ConversationChannel(str(channel).strip().lower())
        except ValueError:
            pass

    query = select(Conversation).options(
        selectinload(Conversation.bot)
    ).where(Conversation.admin_id == admin_id).order_by(Conversation.started_at.desc())

    # Channel filter: when set, only that channel (chat | voice_web | voice_phone | outbound)
    if channel_enum is not None:
        query = query.where(Conversation.channel == channel_enum)

    if bot_id:
        query = query.where(Conversation.bot_id == bot_id)

    if search:
        query = query.where(
            or_(
                Conversation.transcript.ilike(f"%{search}%"),
                Conversation.session_id.ilike(f"%{search}%")
            )
        )

    # Chat-only: require at least one user message. Voice/outbound show all (use transcript/recordings).
    has_user_message = exists().where(
        Message.conversation_id == Conversation.id,
        Message.role == "user"
    )
    if channel_enum == ConversationChannel.CHAT:
        query = query.where(has_user_message)
    elif channel_enum is None:
        # All channels: show all voice/outbound; for chat require at least one user message
        query = query.where(
            or_(
                Conversation.channel != ConversationChannel.CHAT,
                has_user_message
            )
        )

    # Total count with same filters (scoped to admin)
    count_query = select(func.count(Conversation.id)).where(Conversation.admin_id == admin_id)
    if channel_enum is not None:
        count_query = count_query.where(Conversation.channel == channel_enum)
    if channel_enum == ConversationChannel.CHAT:
        count_query = count_query.where(has_user_message)
    elif channel_enum is None:
        count_query = count_query.where(
            or_(
                Conversation.channel != ConversationChannel.CHAT,
                has_user_message
            )
        )
    if bot_id:
        count_query = count_query.where(Conversation.bot_id == bot_id)
    if search:
        count_query = count_query.where(
            or_(
                Conversation.transcript.ilike(f"%{search}%"),
                Conversation.session_id.ilike(f"%{search}%")
            )
        )
    
    total_result = await db.execute(count_query)
    total = total_result.scalar() or 0
    
    # Paginate
    query = query.offset(skip).limit(limit)
    result = await db.execute(query)
    raw_conversations = result.scalars().all()

    # Deduplicate by id and by session_id so each chat is only returned once
    seen_ids: Set[str] = set()
    seen_session_ids: Set[str] = set()
    conversations = []
    for conv in raw_conversations:
        if conv.id in seen_ids:
            continue
        if conv.session_id in seen_session_ids:
            continue
        seen_ids.add(conv.id)
        seen_session_ids.add(conv.session_id)
        conversations.append(conv)

    # Last message time per conversation (for A2: derive duration when ended_at is null)
    conv_ids = [c.id for c in conversations]
    last_msg_result = await db.execute(
        select(Message.conversation_id, func.max(Message.created_at).label("last_at")).where(
            Message.conversation_id.in_(conv_ids)
        ).group_by(Message.conversation_id)
    )
    last_msg_by_conv = {str(row.conversation_id): row.last_at for row in last_msg_result.all()}

    items = []
    for conv in conversations:
        # Get message count
        msg_count_result = await db.execute(
            select(func.count(Message.id)).where(Message.conversation_id == conv.id)
        )
        msg_count = msg_count_result.scalar() or 0

        # Get recording info if it's a call
        has_recording = False
        if conv.channel in [ConversationChannel.VOICE_PHONE, ConversationChannel.VOICE_WEB]:
            rec_result = await db.execute(
                select(CallRecording).where(CallRecording.conversation_id == conv.id).limit(1)
            )
            has_recording = rec_result.scalar_one_or_none() is not None

        # Booking from chat: conversation linked to a lead with source=chat_booking
        has_booking = False
        booking_link = None
        booking_status = None
        if conv.lead_id:
            lead_result = await db.execute(select(Lead).where(Lead.id == conv.lead_id))
            lead = lead_result.scalar_one_or_none()
            if lead and getattr(lead, "source", None) == "chat_booking":
                has_booking = True
                booking_link = getattr(lead, "booking_link", None) or None
                booking_status = getattr(lead, "booking_status", None) or None

        item = conv.to_dict()
        item["message_count"] = msg_count
        item["has_recording"] = has_recording
        item["has_booking"] = has_booking
        item["booking_link"] = booking_link
        item["booking_status"] = booking_status
        # Derive duration: use ended_at - started_at when set; else use last message time - started_at
        if item.get("call_duration") is None and conv.started_at:
            if conv.ended_at:
                delta = conv.ended_at - conv.started_at
                item["call_duration"] = max(0, int(delta.total_seconds()))
            else:
                last_at = last_msg_by_conv.get(str(conv.id))
                if last_at is not None:
                    delta = last_at - conv.started_at
                    item["call_duration"] = max(0, int(delta.total_seconds()))
        # Always show a bot label: bot name, or "Unknown" if bot_id set but bot missing, or "Default" if no bot
        if conv.bot:
            item["bot_name"] = conv.bot.name
        elif conv.bot_id:
            item["bot_name"] = "Unknown"
        else:
            item["bot_name"] = "Default"
        item["state_label"] = _state_label(item.get("state"))
        items.append(item)

    return {
        "items": items,
        "total": total,
    }


@router.get("/conversations/{conversation_id}")
async def get_conversation(
    conversation_id: str,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Get a specific conversation with all messages (must belong to current admin)."""
    result = await db.execute(
        select(Conversation).options(
            selectinload(Conversation.bot)
        ).where(Conversation.id == conversation_id, Conversation.admin_id == admin_id)
    )
    conv = result.scalar_one_or_none()

    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    
    # Get messages (deduplicate by id so each message is only returned once)
    messages_result = await db.execute(
        select(Message).where(
            Message.conversation_id == conversation_id
        ).order_by(Message.created_at)
    )
    raw_messages = messages_result.scalars().all()
    seen_msg_ids: Set[str] = set()
    messages = []
    for m in raw_messages:
        mid = str(m.id)
        if mid in seen_msg_ids:
            continue
        seen_msg_ids.add(mid)
        messages.append(m)
    
    # Get recording if exists
    recording = None
    rec_result = await db.execute(
        select(CallRecording).where(CallRecording.conversation_id == conversation_id)
    )
    rec = rec_result.scalar_one_or_none()
    if rec:
        recording = rec.to_dict()

    # Booking from chat: conversation linked to a lead with source=chat_booking
    has_booking = False
    booking_link = None
    booking_status = None
    if conv.lead_id:
        lead_result = await db.execute(select(Lead).where(Lead.id == conv.lead_id))
        lead = lead_result.scalar_one_or_none()
        if lead and getattr(lead, "source", None) == "chat_booking":
            has_booking = True
            booking_link = getattr(lead, "booking_link", None) or None
            booking_status = getattr(lead, "booking_status", None) or None

    conv_dict = conv.to_dict()
    conv_dict["messages"] = [m.to_dict() for m in messages]
    conv_dict["recording"] = recording
    # Derive duration when not set: ended_at - started_at, or last message time - started_at
    if conv_dict.get("call_duration") is None and conv.started_at:
        if conv.ended_at:
            delta = conv.ended_at - conv.started_at
            conv_dict["call_duration"] = max(0, int(delta.total_seconds()))
        elif messages:
            last_at = max(m.created_at for m in messages)
            delta = last_at - conv.started_at
            conv_dict["call_duration"] = max(0, int(delta.total_seconds()))
    if conv.bot:
        conv_dict["bot_name"] = conv.bot.name
    elif conv.bot_id:
        conv_dict["bot_name"] = "Unknown"
    else:
        conv_dict["bot_name"] = "Default"
    conv_dict["has_booking"] = has_booking
    conv_dict["booking_link"] = booking_link
    conv_dict["booking_status"] = booking_status
    conv_dict["state_label"] = _state_label(conv_dict.get("state"))

    return conv_dict


@router.get("/conversations/{conversation_id}/messages")
async def get_conversation_messages(
    conversation_id: str,
    skip: int = 0,
    limit: int = 100,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Get messages for a conversation (must belong to current admin)."""
    # Check conversation exists and belongs to admin
    conv_result = await db.execute(
        select(Conversation).where(Conversation.id == conversation_id, Conversation.admin_id == admin_id)
    )
    if not conv_result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Conversation not found")
    
    # Get messages
    query = select(Message).where(
        Message.conversation_id == conversation_id
    ).order_by(Message.created_at).offset(skip).limit(limit)
    
    result = await db.execute(query)
    raw_messages = result.scalars().all()
    seen_msg_ids: Set[str] = set()
    messages = []
    for m in raw_messages:
        mid = str(m.id)
        if mid in seen_msg_ids:
            continue
        seen_msg_ids.add(mid)
        messages.append(m)
    
    # Get total (count of messages in conversation for pagination)
    count_result = await db.execute(
        select(func.count(Message.id)).where(Message.conversation_id == conversation_id)
    )
    total = count_result.scalar() or 0
    return {
        "items": [m.to_dict() for m in messages],
        "total": total,
    }


# ============ Call Recordings Endpoints ============

@router.get("/recordings")
async def list_recordings(
    skip: int = 0,
    limit: int = 50,
    transcription_status: Optional[str] = None,
    lead_id: Optional[str] = None,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """List call recordings for current admin. Optionally filter by lead_id."""
    query = select(CallRecording, Conversation).join(
        Conversation, CallRecording.conversation_id == Conversation.id
    ).where(Conversation.admin_id == admin_id).order_by(CallRecording.created_at.desc())

    if transcription_status:
        try:
            status = TranscriptionStatus(transcription_status)
            query = query.where(CallRecording.transcription_status == status)
        except ValueError:
            pass
    
    if lead_id and str(lead_id).strip():
        lead_id_normalized = str(lead_id).strip().lower()
        query = query.where(func.lower(Conversation.lead_id) == lead_id_normalized)
    
    query = query.offset(skip).limit(limit)
    result = await db.execute(query)
    rows = result.all()
    
    items = []
    for recording, conversation in rows:
        item = recording.to_dict()
        item["conversation"] = {
            "id": conversation.id,
            "session_id": conversation.session_id,
            "channel": conversation.channel.value if conversation.channel else None,
            "started_at": conversation.started_at.isoformat() if conversation.started_at else None,
            "ended_at": conversation.ended_at.isoformat() if conversation.ended_at else None,
        }
        items.append(item)
    
    # Get total (scoped to admin)
    count_query = select(func.count(CallRecording.id)).select_from(CallRecording).join(
        Conversation, CallRecording.conversation_id == Conversation.id
    ).where(Conversation.admin_id == admin_id)
    if transcription_status:
        try:
            status = TranscriptionStatus(transcription_status)
            count_query = count_query.where(CallRecording.transcription_status == status)
        except ValueError:
            pass
    if lead_id and str(lead_id).strip():
        lead_id_normalized = str(lead_id).strip().lower()
        count_query = count_query.where(func.lower(Conversation.lead_id) == lead_id_normalized)
    count_result = await db.execute(count_query)
    total = count_result.scalar() or 0
    
    return {
        "items": items,
        "total": total,
    }


@router.get("/recordings/{recording_id}")
async def get_recording(
    recording_id: str,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Get a specific recording with transcript (conversation must belong to current admin)."""
    result = await db.execute(
        select(CallRecording, Conversation).join(
            Conversation, CallRecording.conversation_id == Conversation.id
        ).where(CallRecording.id == recording_id, Conversation.admin_id == admin_id)
    )
    row = result.one_or_none()

    if not row:
        raise HTTPException(status_code=404, detail="Recording not found")
    
    recording, conversation = row
    
    item = recording.to_dict()
    item["conversation"] = conversation.to_dict()
    
    # Get messages for this conversation
    messages_result = await db.execute(
        select(Message).where(
            Message.conversation_id == conversation.id
        ).order_by(Message.created_at)
    )
    messages = messages_result.scalars().all()
    item["conversation"]["messages"] = [m.to_dict() for m in messages]
    
    return item


async def _generate_recording_summary(transcript: str) -> Optional[str]:
    """Generate a 2-3 line summary of the transcript using OpenAI. Returns None on failure."""
    if not (transcript or "").strip():
        return None
    if not getattr(settings, "openai_api_key", None):
        return None
    try:
        from openai import AsyncOpenAI
        client = AsyncOpenAI(api_key=settings.openai_api_key)
        response = await client.chat.completions.create(
            model=settings.openai_expansion_model or settings.openai_model,
            messages=[
                {
                    "role": "system",
                    "content": "Summarize the following call transcript in 2 to 3 short sentences. "
                    "Focus on: what the caller wanted or asked about, what was discussed, and any outcomes or next steps (e.g. booking, follow-up). "
                    "Write from the perspective of the call topic and the caller—do NOT mention the assistant, the AI, or who handled the call or about twilio. "
                    "Use plain language. Do not use bullet points.",
                },
                {"role": "user", "content": transcript.strip()[:12000]},
            ],
            max_tokens=150,
            temperature=0.3,
        )
        summary = (response.choices[0].message.content or "").strip()
        return summary if summary else None
    except Exception:
        return None


@router.get("/recordings/{recording_id}/lead-summary")
async def get_recording_lead_summary(
    recording_id: str,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """
    Get minimal lead details and a short summary for a recording (conversation must belong to current admin).
    """
    result = await db.execute(
        select(CallRecording, Conversation).join(
            Conversation, CallRecording.conversation_id == Conversation.id
        ).where(CallRecording.id == recording_id, Conversation.admin_id == admin_id)
    )
    row = result.one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Recording not found")
    recording, conversation = row

    lead_data = None
    if conversation.lead_id:
        lead_result = await db.execute(
            select(Lead).where(Lead.id == conversation.lead_id)
        )
        lead = lead_result.scalar_one_or_none()
        if lead:
            lead_data = {
                "name": lead.name or "",
                "email": lead.email or "",
                "phone": lead.phone or "",
            }

    if recording.transcription_status != TranscriptionStatus.COMPLETED or not (recording.transcript or "").strip():
        summary = "Not transcribed"
    else:
        summary = await _generate_recording_summary(recording.transcript)
        if not summary:
            summary = "Summary could not be generated."

    return {"lead": lead_data, "summary": summary}


def _twilio_recording_media_url(recording_url: str, format: str = "mp3") -> str:
    """Convert Twilio recording API URL to media URL (e.g. .mp3)."""
    if not recording_url:
        return ""
    # Twilio sends e.g. .../Recordings/RExxx.json or .../Recordings/RExxx
    url = recording_url.rstrip("/")
    if url.endswith(".json"):
        url = url[:-5]  # remove .json
    if not url.endswith(f".{format}"):
        url = f"{url}.{format}"
    return url


@router.get("/recordings/{recording_id}/audio")
async def stream_recording_audio(
    recording_id: str,
    download: bool = False,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """
    Stream recording audio (conversation must belong to current admin).
    Proxies the file from Twilio using server-side credentials.
    Use ?download=1 to force attachment (e.g. for Download button).
    """
    result = await db.execute(
        select(CallRecording).join(
            Conversation, CallRecording.conversation_id == Conversation.id
        ).where(CallRecording.id == recording_id, Conversation.admin_id == admin_id)
    )
    row = result.one_or_none()
    recording = row[0] if row else None
    if not recording or not recording.recording_url:
        raise HTTPException(status_code=404, detail="Recording not found")

    media_url = _twilio_recording_media_url(recording.recording_url, "mp3")
    if not media_url or "api.twilio.com" not in media_url:
        raise HTTPException(status_code=400, detail="Recording URL is not a Twilio URL")

    tw_sid, tw_token, _ = await resolve_twilio_credentials(db, admin_id)
    if not tw_sid or not tw_token:
        raise HTTPException(
            status_code=503,
            detail="Twilio not configured; cannot proxy recording.",
        )

    import httpx
    auth = (tw_sid, tw_token)
    async with httpx.AsyncClient() as client:
        resp = await client.get(media_url, auth=auth, timeout=60.0)
        if resp.status_code != 200:
            raise HTTPException(
                status_code=502,
                detail=f"Twilio returned {resp.status_code} for recording",
            )
        content = resp.content
        content_type = resp.headers.get("content-type", "audio/mpeg")

    disposition = "attachment" if download else "inline"
    return StreamingResponse(
        iter([content]),
        media_type=content_type,
        headers={
            "Content-Disposition": f'{disposition}; filename="recording-{recording_id}.mp3"',
            "Accept-Ranges": "bytes",
        },
    )


@router.post("/recordings/{recording_id}/transcribe")
async def transcribe_recording(
    recording_id: str,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Trigger transcription for a recording (conversation must belong to current admin)."""
    result = await db.execute(
        select(CallRecording).join(
            Conversation, CallRecording.conversation_id == Conversation.id
        ).where(CallRecording.id == recording_id, Conversation.admin_id == admin_id)
    )
    row = result.one_or_none()
    recording = row[0] if row else None

    if not recording:
        raise HTTPException(status_code=404, detail="Recording not found")
    
    if not recording.recording_url:
        raise HTTPException(status_code=400, detail="No recording URL available")
    
    # Mark as processing
    recording.transcription_status = TranscriptionStatus.PROCESSING
    await db.commit()
    
    # In a real implementation, you would:
    # 1. Download the audio from recording_url
    # 2. Send to a transcription service (Deepgram, Whisper, etc.)
    # 3. Store the transcript
    # For now, we'll simulate with a placeholder
    
    try:
        if settings.deepgram_api_key:
            # Use Deepgram for transcription
            import httpx
            
            # Twilio recording URLs require Basic Auth
            media_url = _twilio_recording_media_url(recording.recording_url, "mp3")
            auth = None
            tw_sid, tw_token, _ = await resolve_twilio_credentials(db, admin_id)
            if media_url and "api.twilio.com" in media_url and tw_sid and tw_token:
                auth = (tw_sid, tw_token)
            url = media_url or recording.recording_url

            async with httpx.AsyncClient() as client:
                audio_response = await client.get(url, auth=auth, timeout=60.0)
                if audio_response.status_code != 200:
                    raise Exception("Failed to download recording")
                
                # Send to Deepgram
                dg_response = await client.post(
                    "https://api.deepgram.com/v1/listen",
                    headers={
                        "Authorization": f"Token {settings.deepgram_api_key}",
                        "Content-Type": "audio/mpeg",
                    },
                    content=audio_response.content,
                    params={
                        "model": "nova-2",
                        "smart_format": "true",
                        "diarize": "true",
                    },
                    timeout=120.0,
                )
                
                if dg_response.status_code == 200:
                    data = dg_response.json()
                    transcript = data.get("results", {}).get("channels", [{}])[0].get("alternatives", [{}])[0].get("transcript", "")
                    recording.transcript = transcript
                    recording.transcription_status = TranscriptionStatus.COMPLETED
                    recording.transcribed_at = datetime.utcnow()
                else:
                    recording.transcription_status = TranscriptionStatus.FAILED
                    recording.transcription_error = f"Deepgram error: {dg_response.status_code}"
        else:
            recording.transcription_status = TranscriptionStatus.FAILED
            recording.transcription_error = "No transcription service configured"
        
        await db.commit()
        await db.refresh(recording)
        
        return recording.to_dict()
        
    except Exception as e:
        recording.transcription_status = TranscriptionStatus.FAILED
        recording.transcription_error = str(e)
        await db.commit()
        raise HTTPException(status_code=500, detail=f"Transcription failed: {str(e)}")


# ============ Stats Endpoints ============

@router.get("/stats")
async def get_logs_stats(
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Get statistics about conversations and recordings for current admin."""
    # Total conversations (scoped)
    total_convs = await db.execute(select(func.count(Conversation.id)).where(Conversation.admin_id == admin_id))

    # Conversations by channel (scoped)
    chat_count = await db.execute(
        select(func.count(Conversation.id)).where(
            Conversation.admin_id == admin_id,
            Conversation.channel == ConversationChannel.CHAT
        )
    )
    voice_web_count = await db.execute(
        select(func.count(Conversation.id)).where(
            Conversation.admin_id == admin_id,
            Conversation.channel == ConversationChannel.VOICE_WEB
        )
    )
    voice_phone_count = await db.execute(
        select(func.count(Conversation.id)).where(
            Conversation.admin_id == admin_id,
            Conversation.channel == ConversationChannel.VOICE_PHONE
        )
    )

    # Total recordings (via conversation admin_id)
    total_recordings = await db.execute(
        select(func.count(CallRecording.id)).select_from(CallRecording).join(
            Conversation, CallRecording.conversation_id == Conversation.id
        ).where(Conversation.admin_id == admin_id)
    )

    # Pending transcriptions (scoped)
    pending_transcriptions = await db.execute(
        select(func.count(CallRecording.id)).select_from(CallRecording).join(
            Conversation, CallRecording.conversation_id == Conversation.id
        ).where(
            Conversation.admin_id == admin_id,
            CallRecording.transcription_status == TranscriptionStatus.PENDING
        )
    )

    # Completed transcriptions (scoped)
    completed_transcriptions = await db.execute(
        select(func.count(CallRecording.id)).select_from(CallRecording).join(
            Conversation, CallRecording.conversation_id == Conversation.id
        ).where(
            Conversation.admin_id == admin_id,
            CallRecording.transcription_status == TranscriptionStatus.COMPLETED
        )
    )
    
    return {
        "total_conversations": total_convs.scalar() or 0,
        "chat_conversations": chat_count.scalar() or 0,
        "voice_web_conversations": voice_web_count.scalar() or 0,
        "voice_phone_conversations": voice_phone_count.scalar() or 0,
        "total_recordings": total_recordings.scalar() or 0,
        "pending_transcriptions": pending_transcriptions.scalar() or 0,
        "completed_transcriptions": completed_transcriptions.scalar() or 0,
    }
