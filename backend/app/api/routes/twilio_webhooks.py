"""Twilio webhook endpoints for voice calls."""

import json
import logging
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Request, Response, Depends, WebSocket, WebSocketDisconnect, BackgroundTasks
from fastapi.responses import PlainTextResponse
from sqlalchemy import select, and_, nulls_last
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.database import get_db
from app.models.conversation import Conversation, ConversationChannel, ConversationState, Message
from app.models.lead import Lead, LeadStatus
from app.models.bot import CallRecording, PromptType
from app.models.agent import HumanAgent, bot_agents
from app.config import settings
from app.core.bot_prompts import get_bot_prompt_content
from app.utils.twilio_credentials import resolve_twilio_credentials

logger = logging.getLogger(__name__)

router = APIRouter()


def _escape_twiml(text: str) -> str:
    """Escape text for safe use inside TwiML Say elements."""
    if not text:
        return ""
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )


async def _generate_call_summary_for_agent(conversation_id: str, db: AsyncSession) -> str:
    """
    Generate a brief call summary (not a list of questions) for the human agent before they accept.
    """
    if not settings.openai_api_key:
        return "Call summary unavailable (OpenAI not configured)."
    try:
        result = await db.execute(
            select(Message)
            .where(Message.conversation_id == conversation_id, Message.role == "user")
            .order_by(Message.created_at)
        )
        user_messages = result.scalars().all()
        if not user_messages:
            return "No details from the caller yet."
        caller_content = "\n".join(
            (m.content or "").strip() for m in user_messages if (m.content or "").strip()
        )
        if not caller_content.strip():
            return "No details from the caller yet."
        from openai import AsyncOpenAI
        client = AsyncOpenAI(api_key=settings.openai_api_key)
        response = await client.chat.completions.create(
            model=settings.openai_expansion_model or settings.openai_model,
            messages=[
                {
                    "role": "system",
                    "content": "You write a one- or two-sentence brief for a human agent about to take an escalated call. "
                    "Describe in plain language what the call is about (e.g. 'Caller is asking about pricing for X' or 'Caller needs help with Y'). "
                    "Do NOT list questions or bullet points. Output a single short narrative. Under 150 characters.",
                },
                {
                    "role": "user",
                    "content": "What the caller said during the call:\n\n" + caller_content,
                },
            ],
            max_tokens=80,
            temperature=0.3,
        )
        summary = (response.choices[0].message.content or "").strip()
        return summary if summary else "Caller needs assistance; you will hear the full context when you join."
    except Exception as e:
        logger.warning("Failed to generate call summary for agent: %s", e)
        return "Summary could not be generated. You will hear the caller when you join."


def generate_twiml_response(content: str) -> Response:
    """Generate a TwiML response."""
    return Response(
        content=content,
        media_type="application/xml",
    )


@router.post("/voice/{conversation_id}")
async def voice_webhook(
    conversation_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """
    Handle incoming call or call answered event.
    
    This endpoint returns TwiML that:
    1. Greets the caller
    2. Connects to our Media Stream WebSocket for real-time audio processing
    """
    # Parse form data from Twilio
    form_data = await request.form()
    call_sid = form_data.get("CallSid")
    call_status = form_data.get("CallStatus")
    
    logger.info(f"Voice webhook called: conversation={conversation_id}, call_sid={call_sid}, status={call_status}")
    
    # Get conversation and update with call SID (Conversation.id is String(36))
    try:
        result = await db.execute(
            select(Conversation).where(Conversation.id == conversation_id)
        )
        conversation = result.scalar_one_or_none()
        
        if conversation and call_sid:
            conversation.call_sid = call_sid
            conversation.state = ConversationState.GREETING
            await db.commit()
    except Exception as e:
        logger.error(f"Error updating conversation: {e}")
    
    # Guard: if required API keys are missing, tell the caller and hang up
    from app.core.settings_service import get_missing_voice_keys
    missing = get_missing_voice_keys()
    if missing:
        logger.warning("Voice call blocked — missing keys: %s", missing)
        error_twiml = """<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say>This service is not yet configured. Please contact the administrator to complete the setup.</Say>
    <Hangup/>
</Response>"""
        return generate_twiml_response(error_twiml)

    ws_protocol = "wss" if settings.app_url.startswith("https") else "ws"
    ws_domain = settings.app_url.replace("https://", "").replace("http://", "")

    if getattr(settings, "twilio_conversation_relay_enabled", False):
        # Conversation Relay: Twilio handles STT+TTS on their edge (lower latency)
        relay_url = f"{ws_protocol}://{ws_domain}/ws/conversation-relay/{conversation_id}"
        lang = getattr(settings, "conversation_relay_language", "en-US")
        tts_provider = getattr(settings, "conversation_relay_tts_provider", "Google")
        voice = getattr(settings, "conversation_relay_voice", "en-US-Journey-O")
        transcription_provider = getattr(settings, "conversation_relay_transcription_provider", "Google")
        twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Connect>
        <ConversationRelay url="{relay_url}" language="{lang}" ttsProvider="{tts_provider}" voice="{voice}" transcriptionProvider="{transcription_provider}" interruptible="true" />
    </Connect>
</Response>"""
    else:
        # Media Streams: we handle STT (Deepgram) + TTS (Smallest.ai) ourselves
        ws_url = f"{ws_protocol}://{ws_domain}/ws/twilio-stream/{conversation_id}"
        twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Connect>
        <Stream url="{ws_url}">
            <Parameter name="conversation_id" value="{conversation_id}" />
        </Stream>
    </Connect>
</Response>"""

    return generate_twiml_response(twiml)


@router.post("/voice-inbound")
async def inbound_voice_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """
    Handle inbound calls.
    
    This creates a new conversation and returns TwiML to connect to AI.
    """
    import uuid
    
    form_data = await request.form()
    call_sid = form_data.get("CallSid")
    from_number = form_data.get("From")
    to_number = form_data.get("To")
    
    logger.info(f"Inbound call: from={from_number}, to={to_number}, call_sid={call_sid}")

    # Guard: if required API keys are missing, tell the caller and hang up
    from app.core.settings_service import get_missing_voice_keys
    missing = get_missing_voice_keys()
    if missing:
        logger.warning("Inbound call blocked — missing keys: %s", missing)
        error_twiml = """<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say>This service is not yet configured. Please contact the administrator to complete the setup.</Say>
    <Hangup/>
</Response>"""
        return generate_twiml_response(error_twiml)

    # Create a new conversation for inbound call
    from app.models.conversation import ConversationChannel
    
    session_id = f"inbound_{uuid.uuid4().hex[:12]}"
    
    conversation = Conversation(
        session_id=session_id,
        channel=ConversationChannel.INBOUND,
        call_sid=call_sid,
        caller_phone=(from_number or "").strip() or None,
        state=ConversationState.GREETING,
    )
    
    db.add(conversation)
    await db.commit()
    await db.refresh(conversation)
    
    ws_protocol = "wss" if settings.app_url.startswith("https") else "ws"
    ws_domain = settings.app_url.replace("https://", "").replace("http://", "")

    if getattr(settings, "twilio_conversation_relay_enabled", False):
        relay_url = f"{ws_protocol}://{ws_domain}/ws/conversation-relay/{conversation.id}"
        lang = getattr(settings, "conversation_relay_language", "en-US")
        tts_provider = getattr(settings, "conversation_relay_tts_provider", "Google")
        voice = getattr(settings, "conversation_relay_voice", "en-US-Journey-O")
        transcription_provider = getattr(settings, "conversation_relay_transcription_provider", "Google")
        twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Connect>
        <ConversationRelay url="{relay_url}" language="{lang}" ttsProvider="{tts_provider}" voice="{voice}" transcriptionProvider="{transcription_provider}" interruptible="true" />
    </Connect>
</Response>"""
    else:
        ws_url = f"{ws_protocol}://{ws_domain}/ws/twilio-stream/{conversation.id}"
        twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Connect>
        <Stream url="{ws_url}">
            <Parameter name="conversation_id" value="{str(conversation.id)}" />
        </Stream>
    </Connect>
</Response>"""

    return generate_twiml_response(twiml)


@router.post("/status/{conversation_id}")
async def status_webhook(
    conversation_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """
    Handle call status updates from Twilio.
    
    Called when call status changes: initiated, ringing, answered, completed, failed, etc.
    """
    form_data = await request.form()
    
    call_sid = form_data.get("CallSid")
    call_status = form_data.get("CallStatus")
    call_duration = form_data.get("CallDuration")
    answered_by = form_data.get("AnsweredBy")
    
    logger.info(
        "Status update: conversation=%s, call_sid=%s, status=%s, duration=%s, answered_by=%s",
        conversation_id,
        call_sid,
        call_status,
        call_duration,
        answered_by,
    )
    
    try:
        result = await db.execute(
            select(Conversation).where(Conversation.id == conversation_id)
        )
        conversation = result.scalar_one_or_none()
        
        if conversation:
            # Update based on status (Twilio: initiated, ringing, in-progress, completed, busy, failed, no-answer; some send "active")
            status = (call_status or "").lower()
            duration_seconds = int(call_duration) if str(call_duration or "").isdigit() else 0
            if status == "completed":
                conversation.state = ConversationState.ENDED
                conversation.ended_at = datetime.utcnow()
                conversation.call_duration = duration_seconds
                if conversation.channel == ConversationChannel.OUTBOUND and conversation.lead_id:
                    r = await db.execute(select(Lead).where(Lead.id == conversation.lead_id))
                    lead = r.scalar_one_or_none()
                    if lead:
                        if duration_seconds > 0:
                            # Call connected and lasted long enough to count as contacted.
                            lead.status = LeadStatus.CONTACTED
                        else:
                            # Twilio can report a declined/unanswered outbound call as completed with zero duration.
                            if (lead.call_attempts or 0) < getattr(settings, "outbound_max_retries", 3):
                                from app.telephony.outbound import OutboundCaller

                                caller = OutboundCaller(db)
                                await caller._reschedule(lead)
                                lead.status = LeadStatus.WAITING
                                logger.info(
                                    "Outbound retry scheduled from completed/0-duration call: lead_id=%s",
                                    conversation.lead_id,
                                )
                            else:
                                lead.status = LeadStatus.LOST
                                logger.info(
                                    "Outbound call completed with zero duration and max retries reached: lead_id=%s",
                                    conversation.lead_id,
                                )
            elif status in ("in-progress", "active"):
                conversation.state = ConversationState.ANSWERING
                # CONTACTED as soon as outbound call is answered (user picked up)
                if conversation.channel == ConversationChannel.OUTBOUND and conversation.lead_id:
                    r = await db.execute(select(Lead).where(Lead.id == conversation.lead_id))
                    lead = r.scalar_one_or_none()
                    if lead:
                        lead.status = LeadStatus.CONTACTED
            elif status in ("failed", "busy", "no-answer"):
                conversation.state = ConversationState.ENDED
                conversation.ended_at = datetime.utcnow()
                conversation.transcript = f"Call ended: {call_status}"
                # Schedule retry for outbound calls (e.g. no-answer) if under max attempts
                if conversation.channel == ConversationChannel.OUTBOUND and conversation.lead_id:
                    from app.telephony.outbound import OutboundCaller
                    r = await db.execute(select(Lead).where(Lead.id == conversation.lead_id))
                    lead = r.scalar_one_or_none()
                    if lead and (lead.call_attempts or 0) < getattr(settings, "outbound_max_retries", 3):
                        caller = OutboundCaller(db)
                        await caller._reschedule(lead)
                        lead.status = LeadStatus.WAITING  # not answered; waiting for retry
                        await db.commit()
                        logger.info("Outbound retry scheduled: lead_id=%s, status=%s", conversation.lead_id, call_status)
            await db.commit()
            if conversation.lead_id:
                from app.api.admin_leads_realtime import notify_leads_updated_for_lead

                await notify_leads_updated_for_lead(conversation.lead_id)
    except Exception as e:
        logger.error("Error updating call status: %s", e)
    
    return PlainTextResponse("OK")


@router.post("/gather/{conversation_id}")
async def gather_webhook(
    conversation_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """
    Handle DTMF (keypad) input from Twilio Gather.
    
    Used for menu navigation or specific inputs.
    """
    form_data = await request.form()
    digits = form_data.get("Digits", "")
    
    logger.info(f"Gather input: conversation={conversation_id}, digits={digits}")
    
    # Handle different digit inputs
    if digits == "0":
        # Transfer to human
        twiml = """<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say voice="Polly.Joanna">Please hold while I connect you to a human representative.</Say>
    <Dial>
        <Number>{}</Number>
    </Dial>
</Response>""".format(settings.manager_phone_number or "+1234567890")
    else:
        # Continue with AI
        ws_protocol = "wss" if settings.app_url.startswith("https") else "ws"
        ws_url = f"{ws_protocol}://{settings.app_url.replace('https://', '').replace('http://', '')}/ws/twilio-stream/{conversation_id}"
        
        twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say voice="Polly.Joanna">Continuing our conversation.</Say>
    <Connect>
        <Stream url="{ws_url}" />
    </Connect>
</Response>"""
    
    return generate_twiml_response(twiml)


@router.post("/recording/{conversation_id}")
async def recording_webhook(
    conversation_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """
    Handle recording completed webhook.
    
    Called when a call recording is ready. Persists the recording in call_recordings
    and links it to the conversation so it appears in logs/recordings.
    """
    form_data = await request.form()
    
    recording_sid = form_data.get("RecordingSid")
    recording_url = form_data.get("RecordingUrl")
    recording_duration = form_data.get("RecordingDuration")
    
    logger.info(
        "Recording ready: conversation=%s, sid=%s, url=%s, duration=%s",
        conversation_id, recording_sid, recording_url, recording_duration,
    )
    
    try:
        result = await db.execute(
            select(Conversation).where(Conversation.id == conversation_id)
        )
        conversation = result.scalar_one_or_none()
        
        if not conversation:
            logger.warning("Recording webhook: conversation %s not found", conversation_id)
            return PlainTextResponse("OK")
        
        duration_seconds = None
        if recording_duration is not None and str(recording_duration).isdigit():
            duration_seconds = int(recording_duration)
        
        recording = CallRecording(
            conversation_id=conversation_id,
            twilio_recording_sid=recording_sid,
            recording_url=recording_url,
            duration_seconds=duration_seconds,
        )
        db.add(recording)
        
        # Optionally set on conversation for quick access
        conversation.call_recording_url = recording_url
        await db.commit()
        logger.info("Saved recording for conversation %s (recording_id=%s)", conversation_id, recording.id)
    except Exception as e:
        logger.error("Error handling recording: %s", e)
        await db.rollback()
    
    return PlainTextResponse("OK")


# ============ Voice Escalation / Conference Endpoints ============

# Placeholder numbers that Twilio rejects; do not attempt to dial these
_ESCALATION_PLACEHOLDER_PHONES = frozenset(("+1234567890", "1234567890", "+1234567890123"))


async def _dial_agent_with_summary(conversation_id: str, escalation_phone: str) -> None:
    """Background task: generate call summary then dial agent so caller is not blocked."""
    from app.db.database import AsyncSessionLocal
    from twilio.rest import Client as TwilioClient

    phone_normalized = (escalation_phone or "").strip()
    if not phone_normalized or phone_normalized in _ESCALATION_PLACEHOLDER_PHONES:
        logger.warning(
            "Escalation skipped: phone is placeholder or empty (%r). Set a real agent phone number or MANAGER_PHONE_NUMBER in .env.",
            escalation_phone,
        )
        return

    try:
        async with AsyncSessionLocal() as db:
            call_summary = await _generate_call_summary_for_agent(conversation_id, db)
            conv_r = await db.execute(select(Conversation.admin_id).where(Conversation.id == conversation_id))
            crow = conv_r.first()
            adm = str(crow[0]) if crow and crow[0] else None
            tw_sid, tw_token, tw_phone = await resolve_twilio_credentials(db, adm)
        summary_escaped = _escape_twiml(call_summary)
        if not tw_sid or not tw_token or not (tw_phone and str(tw_phone).strip()):
            logger.warning("Cannot dial agent: Twilio not configured (check .env or admin Settings)")
            return
        client = TwilioClient(tw_sid, tw_token)
        agent_say_summary = (
            f"You have an incoming escalated call. Summary: {summary_escaped}. "
            "Press any key to join the call."
        )
        agent_join_url = f"{settings.app_url}/api/twilio/agent-join/{conversation_id}"
        agent_call = client.calls.create(
            to=phone_normalized,
            from_=tw_phone,
            twiml=f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say voice="Polly.Joanna">{agent_say_summary}</Say>
    <Gather numDigits="1" action="{agent_join_url}" method="POST" timeout="10">
        <Say voice="Polly.Joanna">Press any key to join the call.</Say>
    </Gather>
    <Redirect method="POST">{agent_join_url}</Redirect>
</Response>""",
            status_callback=f"{settings.app_url}/api/twilio/agent-status/{conversation_id}",
            status_callback_event=["initiated", "ringing", "answered", "completed"],
        )
        logger.info(f"Dialed agent: {phone_normalized}, call_sid: {agent_call.sid}")
    except Exception as e:
        logger.error("Background task: failed to dial agent: %s", e, exc_info=True)


@router.get("/hold-music")
async def hold_music_twiml():
    """
    Returns TwiML that plays hold music in a loop. Used as Conference waitUrl
    so the caller hears music while waiting for the agent. Calm, professional tone.
    """
    # Hold music while waiting for agent (use any HTTPS MP3 URL to change the tune)
    music_url = "https://demo.twilio.com/docs/classic.mp3"
    twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Play loop="0">{music_url}</Play>
</Response>"""
    return Response(content=twiml, media_type="application/xml")


@router.post("/escalate/{conversation_id}")
async def escalate_to_human(
    conversation_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """
    Escalate a voice call to a human agent via conference.

    Returns TwiML immediately so the caller hears "Please hold" and hold music right away.
    Agent is dialed in the background (with call summary) so connection is not delayed.
    """
    form_data = await request.form()
    call_sid = form_data.get("CallSid")

    logger.info(f"Escalating call: conversation={conversation_id}, call_sid={call_sid}")

    try:
        # Get conversation, bot, and assigned agent (agent chosen for this voice escalation)
        result = await db.execute(
            select(Conversation).options(
                selectinload(Conversation.bot),
                selectinload(Conversation.assigned_agent),
            ).where(Conversation.id == conversation_id)
        )
        conversation = result.scalar_one_or_none()

        if not conversation:
            logger.error(f"Conversation not found: {conversation_id}")
            return generate_twiml_response("""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say voice="Polly.Joanna">I'm sorry, we're unable to transfer your call right now. Please try again later.</Say>
    <Hangup/>
</Response>""")

        # Find an agent to dial: first try available agents linked to this bot, then any active agent, then assigned, then bot config, then manager
        escalation_phone = None
        chosen_agent = None
        bot_id = conversation.bot_id if conversation.bot_id else None

        if bot_id:
            # Exclude agents we already tried (for retry-after-no-answer)
            tried_ids = (conversation.qualification_data or {}).get("escalation_tried_agent_ids") or []
            # Prefer agents who are both active and available
            base_available = and_(
                bot_agents.c.bot_id == bot_id,
                HumanAgent.is_active == True,
                HumanAgent.is_available == True,
                HumanAgent.phone_number.isnot(None),
                HumanAgent.phone_number != "",
            )
            if tried_ids:
                base_available = and_(base_available, HumanAgent.id.notin_(tried_ids))
            agents_result = await db.execute(
                select(HumanAgent)
                .join(bot_agents, bot_agents.c.agent_id == HumanAgent.id)
                .where(base_available)
                .order_by(nulls_last(HumanAgent.last_active_at.desc()), HumanAgent.id)
            )
            available_agents = agents_result.scalars().all()
            if available_agents:
                chosen_agent = available_agents[0]
                escalation_phone = (chosen_agent.phone_number or "").strip()
                logger.info("Voice escalation: using available agent %s (%s)", chosen_agent.name, chosen_agent.id)
            else:
                # Fallback: any active agent linked to this bot with a phone number (they may not have toggled "available")
                base_active = and_(
                    bot_agents.c.bot_id == bot_id,
                    HumanAgent.is_active == True,
                    HumanAgent.phone_number.isnot(None),
                    HumanAgent.phone_number != "",
                )
                if tried_ids:
                    base_active = and_(base_active, HumanAgent.id.notin_(tried_ids))
                active_result = await db.execute(
                    select(HumanAgent)
                    .join(bot_agents, bot_agents.c.agent_id == HumanAgent.id)
                    .where(base_active)
                    .order_by(nulls_last(HumanAgent.last_active_at.desc()), HumanAgent.id)
                )
                active_agents = active_result.scalars().all()
                if active_agents:
                    chosen_agent = active_agents[0]
                    escalation_phone = (chosen_agent.phone_number or "").strip()
                    logger.info("Voice escalation: no available agents; using active agent %s (%s)", chosen_agent.name, chosen_agent.id)

        if not escalation_phone and conversation.assigned_agent and (conversation.assigned_agent.phone_number or "").strip():
            chosen_agent = conversation.assigned_agent
            escalation_phone = conversation.assigned_agent.phone_number.strip()
        if not escalation_phone and conversation.bot and (conversation.bot.escalation_phone_number or "").strip():
            escalation_phone = conversation.bot.escalation_phone_number.strip()
        if not escalation_phone and (settings.manager_phone_number or "").strip():
            escalation_phone = settings.manager_phone_number.strip()

        if not escalation_phone:
            logger.error("No escalation phone: no agents linked to bot with phone number, and no fallback escalation/manager phone configured")
            return generate_twiml_response("""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say voice="Polly.Joanna">I'm sorry, we're unable to connect you to a team member right now. Please try again later or leave your number and we'll call you back.</Say>
    <Hangup/>
</Response>""")

        # Assign chosen agent to conversation so they see it in their queue
        if chosen_agent:
            conversation.assigned_agent_id = chosen_agent.id

        # Ensure we have a list to track which agents we already tried (for no-answer retry)
        qdata = conversation.qualification_data or {}
        if "escalation_tried_agent_ids" not in qdata:
            qdata["escalation_tried_agent_ids"] = []
            conversation.qualification_data = qdata

        # Create conference name
        conference_name = f"escalation_{conversation_id}"

        # Update conversation state
        conversation.escalated = True
        conversation.escalated_at = datetime.utcnow()
        conversation.state = ConversationState.ESCALATING
        await db.commit()

        # Use bot's escalation prompt for the Say, or default when no bot
        escalation_say = "Please hold while I connect you to a representative."
        if conversation.bot_id:
            escalation_say = (await get_bot_prompt_content(db, conversation.bot_id, PromptType.ESCALATION)) or escalation_say
        escalation_say = _escape_twiml(escalation_say)

        # Return TwiML immediately so caller hears escalation message and hold music without waiting for summary/dial
        hold_music_url = f"{settings.app_url}/api/twilio/hold-music"
        twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say voice="Polly.Joanna">{escalation_say}</Say>
    <Dial>
        <Conference 
            startConferenceOnEnter="true"
            endConferenceOnExit="true"
            statusCallback="{settings.app_url}/api/twilio/conference-status/{conversation_id}"
            statusCallbackEvent="start end join leave"
            waitUrl="{hold_music_url}"
            waitMethod="GET">
            {conference_name}
        </Conference>
    </Dial>
</Response>"""

        # Dial agent in background (generates summary then calls agent) so caller is not blocked
        tw_sid, tw_token, _ = await resolve_twilio_credentials(db, conversation.admin_id)
        if tw_sid and tw_token and escalation_phone:
            background_tasks.add_task(_dial_agent_with_summary, conversation_id, escalation_phone)

        return generate_twiml_response(twiml)
        
    except Exception as e:
        logger.error(f"Error escalating call: {e}")
        return generate_twiml_response("""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say voice="Polly.Joanna">I'm sorry, but I couldn't connect you to a representative. Please try again later.</Say>
    <Hangup/>
</Response>""")


@router.post("/agent-join/{conversation_id}")
async def agent_join_conference(
    conversation_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """
    Handle agent joining after pressing any key. Any key = join; no key (timeout) = decline.
    """
    form_data = await request.form()
    digits = (form_data.get("Digits") or "").strip()
    agent_call_sid = form_data.get("CallSid") or ""

    logger.info("Agent join: conversation=%s, digits=%s", conversation_id, digits)

    # No key pressed (timeout or empty) -> decline
    if not digits:
        try:
            result = await db.execute(
                select(Conversation).where(Conversation.id == conversation_id)
            )
            conversation = result.scalar_one_or_none()
            if conversation:
                qdata = conversation.qualification_data or {}
                tried = list(qdata.get("escalation_tried_agent_ids") or [])
                if conversation.assigned_agent_id:
                    aid = str(conversation.assigned_agent_id)
                    if aid not in tried:
                        tried.append(aid)
                    qdata["escalation_tried_agent_ids"] = tried
                    conversation.qualification_data = qdata
                    conversation.assigned_agent_id = None
                await db.commit()

            if agent_call_sid:
                conv_r = await db.execute(select(Conversation.admin_id).where(Conversation.id == conversation_id))
                crow = conv_r.first()
                adm = str(crow[0]) if crow and crow[0] else None
                sid, token, _ = await resolve_twilio_credentials(db, adm)
                if sid and token:
                    from twilio.rest import Client as TwilioClient
                    client = TwilioClient(sid, token)
                    conference_name = f"escalation_{conversation_id}"
                    conferences = list(client.conferences.list(friendly_name=conference_name, status="in-progress"))
                    if conferences:
                        participants = list(client.conferences(conferences[0].sid).participants.list())
                        for p in participants:
                            if p.call_sid != agent_call_sid:
                                declined_url = f"{settings.app_url}/api/twilio/escalate-declined/{conversation_id}"
                                client.calls(p.call_sid).update(url=declined_url, method="POST")
                                logger.info("Agent did not press key: redirected caller to try-another prompt")
                                break
        except Exception as e:
            logger.error("Error redirecting caller after agent no-key: %s", e, exc_info=True)

        twiml = """<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say voice="Polly.Joanna">Goodbye.</Say>
    <Hangup/>
</Response>"""
        return generate_twiml_response(twiml)

    # Any key pressed -> join conference
    conference_name = f"escalation_{conversation_id}"
    try:
        result = await db.execute(
            select(Conversation).where(Conversation.id == conversation_id)
        )
        conversation = result.scalar_one_or_none()
        if conversation:
            conversation.state = ConversationState.LISTENING
            conversation.control_mode = "human"
            conversation.agent_joined_at = datetime.utcnow()
            await db.commit()
    except Exception as e:
        logger.error("Error updating conversation: %s", e)

    twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say voice="Polly.Joanna">Connecting you to the caller now.</Say>
    <Dial>
        <Conference 
            startConferenceOnEnter="true"
            endConferenceOnExit="false">
            {conference_name}
        </Conference>
    </Dial>
</Response>"""
    return generate_twiml_response(twiml)


@router.post("/agent-join-speech/{conversation_id}")
async def agent_join_conference_speech(
    conversation_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """
    Handle agent's voice response after hearing the summary: "yes" -> join conference, "no" -> decline.
    When agent declines, redirect the caller immediately to "declined - try another?" prompt.
    """
    form_data = await request.form()
    speech_result = (form_data.get("SpeechResult") or "").strip().lower()
    agent_call_sid = form_data.get("CallSid") or ""
    logger.info("Agent join speech: conversation=%s, result=%s", conversation_id, speech_result)

    if "yes" in speech_result or "accept" in speech_result:
        # Redirect to same logic as agent-join (join conference)
        return await agent_join_conference(conversation_id, request, db)

    # No or unclear -> decline: mark agent as tried, redirect caller to "try another?" prompt, then hang up agent
    try:
        result = await db.execute(
            select(Conversation).where(Conversation.id == conversation_id)
        )
        conversation = result.scalar_one_or_none()
        if conversation:
            qdata = conversation.qualification_data or {}
            tried = list(qdata.get("escalation_tried_agent_ids") or [])
            if conversation.assigned_agent_id:
                aid = str(conversation.assigned_agent_id)
                if aid not in tried:
                    tried.append(aid)
                qdata["escalation_tried_agent_ids"] = tried
                conversation.qualification_data = qdata
                conversation.assigned_agent_id = None
            await db.commit()

        if agent_call_sid:
            conv_r = await db.execute(select(Conversation.admin_id).where(Conversation.id == conversation_id))
            crow = conv_r.first()
            adm = str(crow[0]) if crow and crow[0] else None
            sid, token, _ = await resolve_twilio_credentials(db, adm)
            if sid and token:
                from twilio.rest import Client as TwilioClient
                client = TwilioClient(sid, token)
                conference_name = f"escalation_{conversation_id}"
                conferences = list(client.conferences.list(friendly_name=conference_name, status="in-progress"))
                if conferences:
                    participants = list(client.conferences(conferences[0].sid).participants.list())
                    for p in participants:
                        if p.call_sid != agent_call_sid:
                            declined_url = f"{settings.app_url}/api/twilio/escalate-declined/{conversation_id}"
                            client.calls(p.call_sid).update(url=declined_url, method="POST")
                            logger.info("Agent declined: redirected caller %s to try-another prompt", p.call_sid)
                            break
    except Exception as e:
        logger.error("Error redirecting caller after agent decline: %s", e, exc_info=True)

    twiml = """<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say voice="Polly.Joanna">Okay, goodbye.</Say>
    <Hangup/>
</Response>"""
    return generate_twiml_response(twiml)


@router.post("/conference-status/{conversation_id}")
async def conference_status_webhook(
    conversation_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """
    Handle conference status updates.
    Do not set ENDED on conference-end: the caller may have been redirected to "try another agent?"
    and will re-join a new conference. ENDED is set only when we explicitly hang up via escalate-end-call.
    """
    form_data = await request.form()
    status_event = form_data.get("StatusCallbackEvent")
    logger.info("Conference status: conversation=%s, event=%s", conversation_id, status_event)
    # participant-join/leave could be used for metrics; conference-end is not used to set ENDED
    # so that "try next representative" flow can continue (caller leaves conference -> no-answer prompt -> says yes -> re-joins conference)
    return PlainTextResponse("OK")


@router.post("/agent-status/{conversation_id}")
async def agent_call_status_webhook(
    conversation_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """
    Handle agent call status updates (when dialing out to agent).
    When agent doesn't answer: add them to tried list, redirect caller to "try another agent?" prompt.
    """
    form_data = await request.form()
    call_status = form_data.get("CallStatus")

    logger.info("Agent call status: conversation=%s, status=%s", conversation_id, call_status)

    if call_status not in ["busy", "no-answer", "failed", "canceled"]:
        return PlainTextResponse("OK")

    try:
        result = await db.execute(
            select(Conversation).where(Conversation.id == conversation_id)
        )
        conversation = result.scalar_one_or_none()
        if not conversation:
            return PlainTextResponse("OK")

        # Record this agent as tried so we don't call them again (use str() so JSON and NOT IN match)
        qdata = dict(conversation.qualification_data or {})
        tried = list(qdata.get("escalation_tried_agent_ids") or [])
        tried_strs = [str(t) for t in tried]
        if conversation.assigned_agent_id:
            aid = str(conversation.assigned_agent_id)
            if aid not in tried_strs:
                tried_strs.append(aid)
        qdata["escalation_tried_agent_ids"] = tried_strs
        conversation.qualification_data = qdata
        conversation.assigned_agent_id = None
        await db.commit()

        # Redirect the caller (in conference) to "try another agent?" prompt
        sid, token, _ = await resolve_twilio_credentials(db, conversation.admin_id)
        if not sid or not token:
            return PlainTextResponse("OK")
        from twilio.rest import Client as TwilioClient
        client = TwilioClient(sid, token)
        conference_name = f"escalation_{conversation_id}"
        conferences = list(client.conferences.list(friendly_name=conference_name, status="in-progress"))
        if not conferences:
            logger.warning("No in-progress conference found for %s", conversation_id)
            return PlainTextResponse("OK")
        conf_sid = conferences[0].sid
        participants = list(client.conferences(conf_sid).participants.list())
        if not participants:
            logger.warning("No participants in conference %s", conf_sid)
            return PlainTextResponse("OK")
        caller_call_sid = participants[0].call_sid
        no_answer_url = f"{settings.app_url}/api/twilio/escalate-no-answer/{conversation_id}"
        client.calls(caller_call_sid).update(url=no_answer_url, method="POST")
        logger.info("Redirected caller %s to try-another prompt", caller_call_sid)
    except Exception as e:
        logger.error("Error in agent-status no-answer handling: %s", e, exc_info=True)

    return PlainTextResponse("OK")


@router.get("/escalate-declined/{conversation_id}")
@router.post("/escalate-declined/{conversation_id}")
async def escalate_declined_prompt(conversation_id: str):
    """
    When the agent declined the call: tell the caller and ask if they want to try another.
    Same flow as no-answer (Say + Gather -> escalate-retry-action).
    """
    retry_action_url = f"{settings.app_url}/api/twilio/escalate-retry-action/{conversation_id}"
    twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say voice="Polly.Joanna">The representative declined the call. Would you like me to try connecting you to another agent? Say yes or no.</Say>
    <Gather input="speech" speechTimeout="auto" action="{retry_action_url}" method="POST" timeout="10">
        <Say voice="Polly.Joanna">Say yes to try another agent, or no to end the call.</Say>
    </Gather>
    <Say voice="Polly.Joanna">We did not hear a response. Goodbye.</Say>
    <Hangup/>
</Response>"""
    return Response(content=twiml, media_type="application/xml")


@router.get("/escalate-end-call/{conversation_id}")
@router.post("/escalate-end-call/{conversation_id}")
async def escalate_end_call(
    conversation_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Mark conversation ended and return goodbye TwiML. Use when hanging up after escalation flow. ?silent=1 = no Say, just Hangup."""
    try:
        result = await db.execute(
            select(Conversation).where(Conversation.id == conversation_id)
        )
        conv = result.scalar_one_or_none()
        if conv:
            conv.state = ConversationState.ENDED
            conv.ended_at = datetime.utcnow()
            await db.commit()
    except Exception as e:
        logger.warning("escalate-end-call: %s", e)
    # silent comes from query string (e.g. Redirect to end-call?silent=1)
    q = request.query_params
    silent = (q.get("silent") or "").strip().lower() in ("1", "true", "yes")
    if silent:
        twiml = """<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Hangup/>
</Response>"""
    else:
        twiml = """<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say voice="Polly.Joanna">Thank you for calling. Goodbye.</Say>
    <Hangup/>
</Response>"""
    return Response(content=twiml, media_type="application/xml")


@router.get("/escalate-no-answer/{conversation_id}")
@router.post("/escalate-no-answer/{conversation_id}")
async def escalate_no_answer_prompt(conversation_id: str):
    """
    When the first (or next) agent didn't answer: tell the caller and ask if they want to try another.
    Returns TwiML: Say + Gather (speech: say yes or no).
    """
    retry_action_url = f"{settings.app_url}/api/twilio/escalate-retry-action/{conversation_id}"
    end_call_url = f"{settings.app_url}/api/twilio/escalate-end-call/{conversation_id}"
    twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say voice="Polly.Joanna">The representative did not answer. Would you like me to try connecting you to another agent? Say yes or no.</Say>
    <Gather input="speech" speechTimeout="auto" action="{retry_action_url}" method="POST" timeout="10">
        <Say voice="Polly.Joanna">Say yes to try another agent, or no to end the call.</Say>
    </Gather>
    <Say voice="Polly.Joanna">We did not hear a response. Goodbye.</Say>
    <Redirect method="POST">{end_call_url}?silent=1</Redirect>
</Response>"""
    return Response(content=twiml, media_type="application/xml")


def _speech_result_is_yes(speech: str) -> bool:
    """True if the speech clearly indicates yes (accept, try another)."""
    t = (speech or "").strip().lower()
    return any(w in t for w in ("yes", "yeah", "yep", "accept", "please", "try", "another", "connect"))


def _speech_result_is_no(speech: str) -> bool:
    """True if the speech clearly indicates no (decline, end)."""
    t = (speech or "").strip().lower()
    return any(w in t for w in ("no", "nope", "nah", "don't", "dont", "end", "goodbye", "bye", "decline"))


@router.post("/escalate-retry-action/{conversation_id}")
async def escalate_retry_action(
    conversation_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """
    Handle caller's choice after "agent didn't answer": say yes = try next agent, say no = end call.
    Accepts both SpeechResult (speech) and Digits (keypress) for compatibility.
    """
    form_data = await request.form()
    speech_result = (form_data.get("SpeechResult") or "").strip()
    digits = (form_data.get("Digits") or "").strip()

    end_call_url = f"{settings.app_url}/api/twilio/escalate-end-call/{conversation_id}"
    # Speech: yes -> try next, no -> end (redirect so we mark conversation ENDED)
    if speech_result:
        if _speech_result_is_no(speech_result):
            return generate_twiml_response(f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Redirect method="POST">{end_call_url}</Redirect>
</Response>""")
        if not _speech_result_is_yes(speech_result):
            no_answer_url = f"{settings.app_url}/api/twilio/escalate-no-answer/{conversation_id}"
            twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say voice="Polly.Joanna">Sorry, I didn't catch that. Say yes to try another agent, or no to end the call.</Say>
    <Redirect method="POST">{no_answer_url}</Redirect>
</Response>"""
            return generate_twiml_response(twiml)
    else:
        # Keypress fallback: 2 = end, 1 = try next
        if digits == "2":
            return generate_twiml_response(f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Redirect method="POST">{end_call_url}</Redirect>
</Response>""")
        if digits != "1":
            no_answer_url = f"{settings.app_url}/api/twilio/escalate-no-answer/{conversation_id}"
            twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say voice="Polly.Joanna">Say yes to try another agent, or no to end the call.</Say>
    <Redirect method="POST">{no_answer_url}</Redirect>
</Response>"""
            return generate_twiml_response(twiml)

    # Yes (or Digits==1): find next available agent, dial them, put caller back in conference
    try:
        result = await db.execute(
            select(Conversation).options(
                selectinload(Conversation.bot),
            ).where(Conversation.id == conversation_id)
        )
        conversation = result.scalar_one_or_none()
        if not conversation or not conversation.bot_id:
            end_call_url = f"{settings.app_url}/api/twilio/escalate-end-call/{conversation_id}"
            return generate_twiml_response(f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say voice="Polly.Joanna">We're unable to connect you to another team member at this time. Thank you for calling. Goodbye.</Say>
    <Redirect method="POST">{end_call_url}?silent=1</Redirect>
</Response>""")

        tried_ids = (conversation.qualification_data or {}).get("escalation_tried_agent_ids") or []
        tried_ids = [str(t) for t in tried_ids if t]
        # Prefer available agents; fall back to any active agent with a phone number we haven't tried
        retry_available = and_(
            bot_agents.c.bot_id == conversation.bot_id,
            HumanAgent.is_active == True,
            HumanAgent.is_available == True,
            HumanAgent.phone_number.isnot(None),
            HumanAgent.phone_number != "",
        )
        if tried_ids:
            retry_available = and_(retry_available, HumanAgent.id.notin_(tried_ids))
        agents_result = await db.execute(
            select(HumanAgent)
            .join(bot_agents, bot_agents.c.agent_id == HumanAgent.id)
            .where(retry_available)
            .order_by(nulls_last(HumanAgent.last_active_at.desc()), HumanAgent.id)
        )
        available_agents = agents_result.scalars().all()
        if not available_agents:
            # Fallback: any active agent linked to bot with phone number not yet tried
            retry_active = and_(
                bot_agents.c.bot_id == conversation.bot_id,
                HumanAgent.is_active == True,
                HumanAgent.phone_number.isnot(None),
                HumanAgent.phone_number != "",
            )
            if tried_ids:
                retry_active = and_(retry_active, HumanAgent.id.notin_(tried_ids))
            active_result = await db.execute(
                select(HumanAgent)
                .join(bot_agents, bot_agents.c.agent_id == HumanAgent.id)
                .where(retry_active)
                .order_by(nulls_last(HumanAgent.last_active_at.desc()), HumanAgent.id)
            )
            available_agents = active_result.scalars().all()
        if not available_agents:
            end_call_url = f"{settings.app_url}/api/twilio/escalate-end-call/{conversation_id}"
            return generate_twiml_response(f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say voice="Polly.Joanna">No other team members are available to take your call right now. Thank you for calling. Goodbye.</Say>
    <Redirect method="POST">{end_call_url}?silent=1</Redirect>
</Response>""")

        next_agent = available_agents[0]
        escalation_phone = (next_agent.phone_number or "").strip()
        conversation.assigned_agent_id = next_agent.id
        # Mark this agent as tried immediately so we never dial them again on a subsequent retry
        qdata = dict(conversation.qualification_data or {})
        tried = list(qdata.get("escalation_tried_agent_ids") or [])
        tried = [str(t) for t in tried if t]
        agent_id_str = str(next_agent.id)
        if agent_id_str not in tried:
            tried.append(agent_id_str)
        qdata["escalation_tried_agent_ids"] = tried
        conversation.qualification_data = qdata
        await db.commit()

        # Dial next agent in background
        tw_sid, tw_token, _ = await resolve_twilio_credentials(db, conversation.admin_id)
        if tw_sid and tw_token and escalation_phone:
            background_tasks.add_task(_dial_agent_with_summary, conversation_id, escalation_phone)

        # Put caller back in the same conference (they'll hear hold music until agent answers)
        conference_name = f"escalation_{conversation_id}"
        hold_music_url = f"{settings.app_url}/api/twilio/hold-music"
        twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say voice="Polly.Joanna">Connecting you to another representative. Please hold.</Say>
    <Dial>
        <Conference 
            startConferenceOnEnter="true"
            endConferenceOnExit="true"
            statusCallback="{settings.app_url}/api/twilio/conference-status/{conversation_id}"
            statusCallbackEvent="start end join leave"
            waitUrl="{hold_music_url}"
            waitMethod="GET">
            {conference_name}
        </Conference>
    </Dial>
</Response>"""
        return generate_twiml_response(twiml)
    except Exception as e:
        logger.error("Error in escalate-retry-action: %s", e, exc_info=True)
        return generate_twiml_response("""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say voice="Polly.Joanna">Something went wrong. Goodbye.</Say>
    <Hangup/>
</Response>""")


@router.post("/transfer/{conversation_id}")
async def transfer_call(
    conversation_id: str,
    to_number: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """
    Transfer an active call to another number (cold transfer).
    """
    from twilio.rest import Client as TwilioClient
    
    logger.info(f"Transferring call: conversation={conversation_id}, to={to_number}")
    
    try:
        result = await db.execute(
            select(Conversation).where(Conversation.id == conversation_id)
        )
        conversation = result.scalar_one_or_none()
        
        if not conversation or not conversation.call_sid:
            return {"error": "No active call found"}
        
        sid, token, phone = await resolve_twilio_credentials(db, conversation.admin_id)
        if not sid or not token:
            return {"error": "Twilio not configured"}
        if not phone or not str(phone).strip():
            return {"error": "Twilio caller ID not configured"}

        client = TwilioClient(sid, token)

        # Update the call to transfer
        call = client.calls(conversation.call_sid).update(
            twiml=f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say voice="Polly.Joanna">Transferring your call now.</Say>
    <Dial callerId="{phone}">
        <Number>{to_number}</Number>
    </Dial>
</Response>"""
        )
        
        # Update conversation
        conversation.escalated = True
        conversation.escalated_at = datetime.utcnow()
        conversation.state = ConversationState.ESCALATING
        await db.commit()
        
        return {"message": "Call transferred", "call_sid": call.sid}
        
    except Exception as e:
        logger.error(f"Error transferring call: {e}")
        return {"error": str(e)}
