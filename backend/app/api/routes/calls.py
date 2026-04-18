"""Call management API routes."""

import logging
import os
from datetime import datetime
from typing import Optional, List
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.database import get_db, AsyncSessionLocal
from app.models.lead import Lead, LeadStatus
from app.models.conversation import Conversation, ConversationChannel, ConversationState
from app.models.bot import Bot
from app.config import settings, get_webhook_base_url_for_twilio
from app.utils.twilio_credentials import resolve_twilio_credentials
from app.utils.admin_scope import resolve_admin_id_for_lead_and_bot
from app.api.deps import require_admin_id

logger = logging.getLogger(__name__)
router = APIRouter()


class OutboundCallRequest(BaseModel):
    """Outbound call request."""
    lead_id: str
    force: bool = False  # Force call even if outside business hours
    bot_id: Optional[str] = None  # Bot (and its knowledge bases) for this call; falls back to default_outbound_bot_id if not set


class EscalateCallRequest(BaseModel):
    """Escalate call request."""
    conversation_id: str
    reason: Optional[str] = "user_request"


class CallResponse(BaseModel):
    """Call response."""
    id: str
    session_id: str
    channel: str
    lead_id: Optional[str]
    state: str
    call_sid: Optional[str]
    call_duration: Optional[int]
    escalated: bool
    started_at: str
    ended_at: Optional[str]


@router.post("/outbound")
async def initiate_outbound_call(
    request: OutboundCallRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """
    Initiate an outbound AI call to a lead.
    
    This will:
    1. Verify the lead exists
    2. Check business hours (unless force=True)
    3. Create a conversation record
    4. Trigger Twilio outbound call
    5. Connect to AI voice pipeline
    """
    try:
        # Guard: refuse to call if required API keys are not configured in admin console
        from app.core.settings_service import get_missing_voice_keys
        missing = get_missing_voice_keys()
        if missing:
            raise HTTPException(
                status_code=400,
                detail=(
                    "Cannot place call — required API keys are not configured. "
                    "Go to Admin → Settings and fill in: " + ", ".join(missing)
                ),
            )

        # Get lead (Lead.id is String(36), not UUID)
        result = await db.execute(select(Lead).where(Lead.id == request.lead_id))
        lead = result.scalar_one_or_none()

        if not lead:
            raise HTTPException(status_code=404, detail="Lead not found")

        if not lead.phone or not str(lead.phone).strip():
            raise HTTPException(
                status_code=400,
                detail="Lead has no phone number. Edit the lead and add a valid phone number (e.g. +1234567890).",
            )

        # Check business hours (in configured timezone, e.g. IST)
        if not request.force:
            from zoneinfo import ZoneInfo
            tz_name = settings.business_hours_timezone or "UTC"
            try:
                tz = ZoneInfo(tz_name)
            except Exception:
                tz = ZoneInfo("UTC")
            now_in_tz = datetime.now(tz)
            current_hour = now_in_tz.hour
            if not (settings.business_hours_start <= current_hour < settings.business_hours_end):
                raise HTTPException(
                    status_code=400,
                    detail=f"Outside business hours ({settings.business_hours_start}:00 - {settings.business_hours_end}:00 {tz_name})"
                )

        # Create conversation record (bot_id so voice RAG / Bolna agent uses that bot's knowledge bases)
        import uuid
        session_id = f"outbound_{uuid.uuid4().hex[:12]}"
        # 1) Explicit bot from request (admin "Bot for this call"), 2) DB default (Set as default / last Test call), 3) env fallback
        bot_id = request.bot_id
        if bot_id is None:
            default_bot_result = await db.execute(
                select(Bot.id).where(Bot.is_default_for_calls == True).limit(1)
            )
            default_bot_row = default_bot_result.first()
            if default_bot_row:
                bot_id = str(default_bot_row[0])
        if bot_id is None:
            from app.utils.outbound_bot import resolve_default_outbound_bot_id
            bot_id = await resolve_default_outbound_bot_id(db)

        scoped_admin_id = await resolve_admin_id_for_lead_and_bot(
            db, lead_admin_id=lead.admin_id, bot_id=bot_id
        )

        conversation = Conversation(
            session_id=session_id,
            channel=ConversationChannel.OUTBOUND,
            lead_id=lead.id,
            bot_id=bot_id,
            state=ConversationState.GREETING,
            admin_id=scoped_admin_id,
        )

        db.add(conversation)
        await db.commit()
        await db.refresh(conversation)

        from app.utils.phone import normalize_phone_e164
        raw_phone = str(lead.phone).strip()
        to_number = normalize_phone_e164(raw_phone)
        # Log so you can verify the number being dialed (masked: last 4 digits only)
        last4 = to_number[-4:] if len(to_number) >= 4 else "????"
        logger.info(
            "Outbound call placing to ***%s (lead_id=%s). E.164 normalized so it matches Twilio Verified Caller IDs.",
            last4, request.lead_id,
        )

        # ----- Bolna AI path: use Bolna for outbound (STT/LLM/TTS handled by Bolna; KB from app) -----
        # Prefer os.environ so Docker env_file is used; fallback to settings
        from app.config import get_bolna_outbound_config
        use_bolna, bolna_key, bolna_agent, bolna_flag = get_bolna_outbound_config()
        if not use_bolna:
            logger.info(
                "Outbound: using Twilio (Bolna not selected: use_bolna_for_outbound=%s, bolna_api_key set=%s, default_bolna_agent_id set=%s)",
                bolna_flag, bool(bolna_key), bool(bolna_agent),
            )
        else:
            logger.info("Outbound: using Bolna AI for this call")
        if use_bolna:
            from app.telephony.bolna_provider import BolnaProvider, get_bolna_agent_id_for_bot
            agent_id = get_bolna_agent_id_for_bot(bot_id)
            logger.info("Outbound Bolna: using bot_id=%s (default bot's KB will be sent as knowledge_context)", bot_id)
            if not agent_id:
                raise HTTPException(
                    status_code=503,
                    detail="Bolna agent not mapped for this bot. Set DEFAULT_BOLNA_AGENT_ID or BOLNA_BOT_AGENT_IDS in .env.",
                )
            bolna = BolnaProvider(api_key=bolna_key)
            # Omit from_number so Bolna uses the agent's configured caller ID (Twilio/Plivo in Bolna dashboard).
            from_number = None
            user_data = {
                "conversation_id": str(conversation.id),
                "lead_name": (lead.name or "").strip() or "there",
                "lead_phone": to_number,
                "bot_id": str(bot_id),
                "after_answer_prompt": "After each answer, briefly ask: 'Anything else I can help you with?' so the user knows you've finished.",
            }
            if scoped_admin_id:
                user_data["admin_id"] = scoped_admin_id
            # Load default bot: send its name for greeting ("Hello, this is {bot_name}") and its KB as knowledge_context
            bot_result = await db.execute(
                select(Bot).options(selectinload(Bot.knowledge_bases)).where(Bot.id == bot_id)
            )
            bot_loaded = bot_result.scalar_one_or_none()
            if bot_loaded:
                user_data["bot_name"] = (getattr(bot_loaded, "nickname", None) or getattr(bot_loaded, "name", None) or "Assistant").strip()
                logger.info("Outbound Bolna: bot_id=%s bot_name=%r", bot_id, user_data["bot_name"])
            kbs = getattr(bot_loaded, "knowledge_bases", None) if bot_loaded else None
            if not kbs:
                logger.warning(
                    "Outbound Bolna: bot_id=%s has NO knowledge_bases linked. Bolna agent will not get app KB. Link KBs to this bot in the app, and ensure agent system prompt contains {knowledge_context}.",
                    bot_id,
                )
            else:
                kb_ids = [str(kb.id) for kb in kbs]
                kb_names = [getattr(kb, "name", kb.id) for kb in kbs]
                logger.info("Outbound Bolna: bot has %d KB(s): ids=%s names=%s", len(kb_ids), kb_ids, kb_names)
                from app.rag.retriever import get_kb_content_for_bolna
                user_cap = getattr(settings, "bolna_user_data_max_chars", 50000)
                if getattr(settings, "bolna_kb_use_full_cap", False):
                    max_kb_chars = max(0, user_cap - 10000)  # reserve 10k for other user_data keys
                else:
                    max_kb_chars = getattr(settings, "bolna_kb_max_chars", None) or 49000
                    max_kb_chars = min(max_kb_chars, user_cap)
                kb_content = await get_kb_content_for_bolna(kb_ids, db, max_chars=max_kb_chars)
                if kb_content:
                    user_data["knowledge_context"] = kb_content
                    logger.info(
                        "Outbound Bolna: sending knowledge_context=%d chars (Bolna must use {knowledge_context} in agent system prompt)",
                        len(kb_content),
                    )
                else:
                    logger.warning(
                        "Outbound Bolna: KB content empty for kb_ids=%s. Bolna will NOT have app KB. Check: (1) sources COMPLETED, (2) ingestion run, (3) agent system prompt has {knowledge_context}.",
                        kb_ids,
                    )
            if "knowledge_context" not in user_data:
                logger.warning(
                    "Outbound Bolna: user_data has NO knowledge_context — agent answers will not use this app's KB. Fix: link KBs to bot, run ingestion, and put {knowledge_context} in Bolna agent system prompt.",
                )
            logger.info("Outbound Bolna: user_data keys sent: %s", list(user_data.keys()))
            result = await bolna.start_outbound_call(
                agent_id=agent_id,
                to_number=to_number,
                from_number=from_number,
                user_data=user_data,
            )
        else:
            # ----- Twilio path: our backend handles STT (Deepgram) + LLM + TTS; webhook connects to Twilio stream -----
            tw_sid, tw_token, tw_phone = await resolve_twilio_credentials(db, scoped_admin_id)
            if not tw_sid or not tw_token:
                raise HTTPException(
                    status_code=503,
                    detail="Twilio not configured. Set TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN in .env or save them in Admin → Settings.",
                )
            if not tw_phone or not str(tw_phone).strip():
                raise HTTPException(
                    status_code=503,
                    detail="Twilio caller ID missing. Set TWILIO_PHONE_NUMBER in .env or your Twilio phone in Settings. Must be a Twilio number.",
                )
            from app.telephony.twilio_provider import TwilioProvider
            provider = TwilioProvider(
                account_sid=tw_sid,
                auth_token=tw_token,
                phone_number=tw_phone,
            )
            try:
                base = get_webhook_base_url_for_twilio()
            except ValueError as e:
                raise HTTPException(status_code=400, detail=str(e))
            webhook_url = f"{base}/api/twilio/voice/{conversation.id}"
            status_callback = f"{base}/api/twilio/status/{conversation.id}"
            recording_callback = f"{base}/api/twilio/recording/{conversation.id}"
            result = await provider.start_outbound_call(
                to_number=to_number,
                webhook_url=webhook_url,
                status_callback=status_callback,
                record=True,
                recording_status_callback=recording_callback,
            )

        if result.success:
            # Status = CALLING while dialing; CONTACTED/WAITING set by status webhook when call ends
            conversation.call_sid = result.call_sid
            lead.call_attempts += 1
            lead.last_call_at = datetime.utcnow()
            lead.status = LeadStatus.CALLING
            db.add(lead)  # ensure lead is in session so update is flushed after first commit()
            await db.commit()
            await db.refresh(lead)  # so to_dict() reflects persisted state

            from app.api.admin_leads_realtime import notify_leads_updated_for_lead

            await notify_leads_updated_for_lead(str(lead.id))

            return {
                "message": "Outbound call initiated" + (" (Bolna AI)" if use_bolna else " (Twilio)"),
                "conversation_id": str(conversation.id),
                "session_id": session_id,
                "lead_phone": to_number,
                "call_sid": result.call_sid,
                "status": "connecting",
                "lead": lead.to_dict(),
                "provider": "bolna" if use_bolna else "twilio",
            }
        else:
            # Call failed (e.g. Twilio or Bolna API error)
            conversation.state = ConversationState.ENDED
            conversation.ended_at = datetime.utcnow()
            await db.commit()

            err = (result.error or "").strip()
            # Trial: Twilio requires the *recipient* (lead) to be in Verified Caller IDs — not your number or caller ID.
            if "trial" in err.lower() and "verified" in err.lower():
                detail = (
                    "Trial accounts can only call numbers in Twilio's Verified Caller IDs. "
                    "We send the lead's number in E.164 format (+digits only). In Twilio Console → Phone Numbers → Manage → Verified Caller IDs, the number must match exactly (e.g. +919912345678). "
                    "If the lead's number is already verified but you still see this error, ensure the verified entry uses the same E.164 form (no spaces; leading +). "
                    "The Twilio account must be the one connected to Bolna (Providers → Twilio). To call any number without verification, upgrade that Twilio account from trial."
                )
                raise HTTPException(status_code=400, detail=detail)
            raise HTTPException(
                status_code=500,
                detail=f"Failed to initiate call: {err}"
            )

    except HTTPException:
        raise
    except Exception as e:
        # Ensure 500 always returns a JSON body with the real error so the UI can show it
        raise HTTPException(
            status_code=500,
            detail=f"Error initiating call: {str(e)}"
        )


@router.post("/process-pending")
async def process_pending_outbound_calls():
    """
    Process scheduled outbound calls that are due.
    Call this every minute (e.g. cron: * * * * * curl -X POST http://localhost:8000/api/calls/process-pending)
    so qualified leads get called after OUTBOUND_QUALIFIED_DELAY_SECONDS.
    """
    from app.telephony.outbound import process_pending_calls
    async with AsyncSessionLocal() as db:
        await process_pending_calls(db)
    return {"message": "Pending outbound calls processed"}


@router.post("/escalate")
async def escalate_call(
    request: EscalateCallRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Escalate a call to a human manager.
    
    This will:
    1. Update conversation state to ESCALATING
    2. Create a Twilio conference
    3. Add the current call to conference
    4. Dial the manager and add to conference
    5. Switch AI to listening mode
    """
    # Get conversation
    result = await db.execute(
        select(Conversation).where(Conversation.id == UUID(request.conversation_id))
    )
    conversation = result.scalar_one_or_none()
    
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")
    
    if conversation.escalated:
        raise HTTPException(status_code=400, detail="Call already escalated")
    
    # Check manager phone is configured
    if not settings.manager_phone_number:
        raise HTTPException(
            status_code=503,
            detail="Manager phone number not configured"
        )
    
    # Update conversation
    conversation.escalated = True
    conversation.escalated_at = datetime.utcnow()
    conversation.escalation_reason = request.reason
    conversation.state = ConversationState.ESCALATING
    
    await db.commit()
    
    # In production, this would:
    # 1. Create Twilio conference
    # 2. Move current call to conference
    # 3. Dial manager and add to conference
    # 4. Return conference details
    
    return {
        "message": "Escalation initiated",
        "conversation_id": str(conversation.id),
        "manager_phone": settings.manager_phone_number,
        "status": "connecting_manager",
    }


# @router.get("", response_model=List[CallResponse])
# async def list_calls(
#     channel: Optional[ConversationChannel] = None,
#     escalated: Optional[bool] = None,
#     limit: int = 50,
#     offset: int = 0,
#     admin_id: str = Depends(require_admin_id),
#     db: AsyncSession = Depends(get_db),
# ):
#     print(f"list_calls: admin_id={admin_id} channel={channel} escalated={escalated} limit={limit} offset={offset}")
#     """List calls/conversations with optional filtering."""
#     query = select(Conversation).where(Conversation.admin_id == admin_id).order_by(Conversation.started_at.desc())
    
#     if channel:
#         query = query.where(Conversation.channel == channel)
#     if escalated is not None:
#         query = query.where(Conversation.escalated == escalated)
    
#     query = query.limit(limit).offset(offset)
#     result = await db.execute(query)
#     conversations = result.scalars().all()
#     print(f"list_calls: fetched {len(conversations)} conversations with channel={channel} escalated={escalated}")
#     return [
#         CallResponse(
#             id=str(c.id),
#             session_id=c.session_id,
#             channel=c.channel.value if c.channel else None,
#             lead_id=str(c.lead_id) if c.lead_id else None,
#             state=c.state.value if c.state else None,
#             call_sid=c.call_sid,
#             call_duration=c.call_duration,
#             escalated=c.escalated,
#             started_at=c.started_at.isoformat() if c.started_at else None,
#             ended_at=c.ended_at.isoformat() if c.ended_at else None,
#         )
#         for c in conversations
#     ]


@router.get("", response_model=List[CallResponse])
async def list_calls(
    escalated: Optional[bool] = None,
    limit: int = 50,
    offset: int = 0,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    print(f"list_calls: admin_id={admin_id} escalated={escalated} limit={limit} offset={offset}")
    """List calls/conversations with optional filtering."""
    voice_channels = ['voice_web', 'outbound']
    query = select(Conversation).where(Conversation.admin_id == admin_id).where(Conversation.channel.in_(voice_channels)).order_by(Conversation.started_at.desc())

    if escalated is not None:
        query = query.where(Conversation.escalated == escalated)

    query = query.limit(limit).offset(offset)
    result = await db.execute(query)
    conversations = result.scalars().all()
    print(f"list_calls: fetched {len(conversations)} conversations with escalated={escalated}")
    return [
        CallResponse(
            id=str(c.id),
            session_id=c.session_id,
            channel=c.channel.value if c.channel else None,
            lead_id=str(c.lead_id) if c.lead_id else None,
            state=c.state.value if c.state else None,
            call_sid=c.call_sid,
            call_duration=c.call_duration,
            escalated=c.escalated,
            started_at=c.started_at.isoformat() if c.started_at else None,
            ended_at=c.ended_at.isoformat() if c.ended_at else None,
        )
        for c in conversations
    ]


@router.get("/{conversation_id}", response_model=CallResponse)
async def get_call(conversation_id: UUID, db: AsyncSession = Depends(get_db)):
    """Get a specific call/conversation by ID."""
    result = await db.execute(
        select(Conversation).where(Conversation.id == conversation_id)
    )
    conversation = result.scalar_one_or_none()
    
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")
    
    return CallResponse(
        id=str(conversation.id),
        session_id=conversation.session_id,
        channel=conversation.channel.value if conversation.channel else None,
        lead_id=str(conversation.lead_id) if conversation.lead_id else None,
        state=conversation.state.value if conversation.state else None,
        call_sid=conversation.call_sid,
        call_duration=conversation.call_duration,
        escalated=conversation.escalated,
        started_at=conversation.started_at.isoformat() if conversation.started_at else None,
        ended_at=conversation.ended_at.isoformat() if conversation.ended_at else None,
    )


@router.get("/{conversation_id}/transcript")
async def get_call_transcript(conversation_id: UUID, db: AsyncSession = Depends(get_db)):
    """Get the transcript of a call."""
    from app.models.conversation import Message
    
    result = await db.execute(
        select(Conversation).where(Conversation.id == conversation_id)
    )
    conversation = result.scalar_one_or_none()
    
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")
    
    # Get messages
    messages_result = await db.execute(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at)
    )
    messages = messages_result.scalars().all()
    
    return {
        "conversation_id": str(conversation.id),
        "transcript": conversation.transcript,
        "messages": [m.to_dict() for m in messages],
        "summary": conversation.summary,
    }


@router.get("/stats/overview")
async def get_call_stats(db: AsyncSession = Depends(get_db)):
    """Get call statistics overview."""
    from sqlalchemy import func
    
    # Total calls
    total_result = await db.execute(select(func.count(Conversation.id)))
    total = total_result.scalar()
    
    # Calls by channel
    channel_query = select(
        Conversation.channel, func.count(Conversation.id)
    ).group_by(Conversation.channel)
    channel_result = await db.execute(channel_query)
    by_channel = {str(row[0].value): row[1] for row in channel_result.all() if row[0]}
    
    # Escalation rate
    escalated_result = await db.execute(
        select(func.count(Conversation.id)).where(Conversation.escalated == True)
    )
    escalated_count = escalated_result.scalar()
    
    # Average duration
    duration_result = await db.execute(
        select(func.avg(Conversation.call_duration)).where(
            Conversation.call_duration.isnot(None)
        )
    )
    avg_duration = duration_result.scalar()
    
    return {
        "total_calls": total,
        "by_channel": by_channel,
        "escalated": escalated_count,
        "escalation_rate": (escalated_count / total * 100) if total > 0 else 0,
        "avg_duration_seconds": round(avg_duration, 1) if avg_duration else None,
    }
