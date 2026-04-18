"""Outbound calling system."""

import asyncio
import logging
from datetime import datetime, timedelta
from typing import Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

logger = logging.getLogger(__name__)


async def _notify_lead_listeners(lead_id) -> None:
    try:
        from app.api.admin_leads_realtime import notify_leads_updated_for_lead

        await notify_leads_updated_for_lead(str(lead_id))
    except Exception:
        pass


from app.models.lead import Lead, LeadStatus
from app.models.conversation import Conversation, ConversationChannel, ConversationState
from app.models.bot import Bot
from app.telephony.twilio_provider import TwilioProvider
from app.config import settings, get_webhook_base_url_for_twilio
from app.utils.outbound_bot import resolve_default_outbound_bot_id
from app.utils.twilio_credentials import resolve_twilio_credentials
from app.utils.admin_scope import resolve_admin_id_for_lead_and_bot


def _use_bolna_for_outbound() -> bool:
    """True if Bolna is enabled and configured for outbound calls. Prefers os.environ (Docker env_file)."""
    from app.config import get_bolna_outbound_config
    use_bolna, _key, _agent_id, _ = get_bolna_outbound_config()
    return use_bolna


class OutboundCaller:
    """
    Manages outbound AI calling to leads.
    
    When USE_BOLNA_FOR_OUTBOUND=true and Bolna is configured, uses Bolna AI (STT/LLM/TTS).
    Otherwise uses Twilio + our voice pipeline (Deepgram + OpenAI).
    """

    def __init__(self, db: AsyncSession):
        self.db = db

    async def schedule_call(
        self,
        lead_id: UUID,
        delay_seconds: Optional[int] = None,
    ):
        """
        Schedule an outbound call to a lead.
        
        Args:
            lead_id: Lead to call
            delay_seconds: Delay before calling (default from settings)
        """
        delay = delay_seconds or settings.outbound_call_delay_seconds
        
        # Get lead (Lead.id is String(36); compare as string to avoid PostgreSQL varchar vs uuid error)
        lead_id_str = str(lead_id)
        result = await self.db.execute(select(Lead).where(Lead.id == lead_id_str))
        lead = result.scalar_one_or_none()

        if not lead:
            return

        # Calculate next call time
        next_call = datetime.utcnow() + timedelta(seconds=delay)
        
        # Adjust for business hours
        next_call = self._adjust_for_business_hours(next_call)
        
        # Update lead: queued for outbound call (so multiple leads show as "queued")
        lead.next_call_at = next_call
        lead.status = LeadStatus.QUEUED
        await self.db.commit()
        await _notify_lead_listeners(lead_id_str)

    async def make_call(self, lead_id: UUID) -> bool:
        """
        Make an outbound call to a lead.

        Args:
            lead_id: Lead to call

        Returns:
            True if call was initiated successfully
        """
        # Get lead (Lead.id is String(36); compare as string to avoid PostgreSQL varchar vs uuid error)
        lead_id_str = str(lead_id)
        result = await self.db.execute(select(Lead).where(Lead.id == lead_id_str))
        lead = result.scalar_one_or_none()

        if not lead:
            return False

        # Never place outbound calls to test leads
        if getattr(lead, "is_test", None) == "true":
            return False

        # Check if within business hours (uses configured timezone — same logic as manual call in calls.py)
        if not self._is_business_hours():
            tz_name = (getattr(settings, "business_hours_timezone", None) or "UTC").strip()
            logger.info(
                "Outbound: outside business hours (%02d:00–%02d:00 %s), rescheduling lead %s",
                settings.business_hours_start, settings.business_hours_end, tz_name, lead_id_str,
            )
            await self._reschedule(lead)
            return False

        # Check retry limits
        if lead.call_attempts >= settings.outbound_max_retries:
            logger.warning(
                "Outbound: max retries (%d) reached for lead %s — marking LOST",
                settings.outbound_max_retries, lead_id_str,
            )
            lead.status = LeadStatus.LOST
            lead.notes = (lead.notes or "") + "\nMax call attempts reached."
            await self.db.commit()
            await _notify_lead_listeners(lead_id_str)
            return False
        
        # Create conversation record (use default outbound bot from config or by name)
        import uuid
        session_id = f"outbound_{uuid.uuid4().hex[:12]}"
        bot_id = await resolve_default_outbound_bot_id(self.db)
        scoped_admin_id = await resolve_admin_id_for_lead_and_bot(
            self.db, lead_admin_id=lead.admin_id, bot_id=bot_id
        )
        conversation = Conversation(
            session_id=session_id,
            channel=ConversationChannel.OUTBOUND,
            lead_id=lead.id,
            state=ConversationState.GREETING,
            bot_id=bot_id,
            admin_id=scoped_admin_id,
        )
        self.db.add(conversation)
        await self.db.commit()
        await self.db.refresh(conversation)

        from app.utils.phone import normalize_phone_e164
        to_number = normalize_phone_e164(str(lead.phone).strip())

        # ----- Bolna AI path (when enabled: Bolna handles STT/LLM/TTS; KB configured per agent in Bolna dashboard) -----
        if _use_bolna_for_outbound():
            from app.config import get_bolna_outbound_config
            from app.telephony.bolna_provider import BolnaProvider, get_bolna_agent_id_for_bot
            _ok, bolna_key, _agent_id, _ = get_bolna_outbound_config()
            agent_id = get_bolna_agent_id_for_bot(bot_id)
            if not agent_id:
                logger.warning("Outbound: Bolna agent not mapped for bot_id=%s; rescheduling", bot_id)
                await self._reschedule_after_rollback(lead_id_str)
                return False
            try:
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
                # Send default bot name (for "Hello, this is {bot_name}") and KB as knowledge_context
                if bot_id:
                    bot_result = await self.db.execute(
                        select(Bot).options(selectinload(Bot.knowledge_bases)).where(Bot.id == bot_id)
                    )
                    bot_loaded = bot_result.scalar_one_or_none()
                    if bot_loaded:
                        user_data["bot_name"] = (getattr(bot_loaded, "nickname", None) or getattr(bot_loaded, "name", None) or "Assistant").strip()
                    if bot_loaded and getattr(bot_loaded, "knowledge_bases", None):
                        kb_ids = [str(kb.id) for kb in bot_loaded.knowledge_bases]
                        from app.rag.retriever import get_kb_content_for_bolna
                        user_cap = getattr(settings, "bolna_user_data_max_chars", 50000)
                        if getattr(settings, "bolna_kb_use_full_cap", False):
                            max_kb_chars = max(0, user_cap - 10000)  # reserve 10k for other user_data keys
                        else:
                            max_kb_chars = getattr(settings, "bolna_kb_max_chars", None) or 49000
                            max_kb_chars = min(max_kb_chars, user_cap)
                        kb_content = await get_kb_content_for_bolna(kb_ids, self.db, max_chars=max_kb_chars)
                        if kb_content:
                            user_data["knowledge_context"] = kb_content
                call_result = await bolna.start_outbound_call(
                    agent_id=agent_id,
                    to_number=to_number,
                    from_number=from_number,
                    user_data=user_data,
                )
            except Exception as e:
                logger.warning("Outbound call not placed (Bolna error): lead_id=%s, error=%s", lead_id_str, e)
                await self._reschedule_after_rollback(lead_id_str)
                return False
        else:
            # ----- Twilio path: our backend voice pipeline (Deepgram + OpenAI); APP_URL must be public -----
            try:
                base = get_webhook_base_url_for_twilio()
            except ValueError as e:
                logger.warning(
                    "Outbound: APP_URL is not a public URL — Twilio cannot reach it. "
                    "Set APP_URL=https://your-domain.com in .env. lead_id=%s, error=%s",
                    lead_id_str, e,
                )
                await self._reschedule_after_rollback(lead_id_str)
                return False
            webhook_url = f"{base}/api/twilio/voice/{conversation.id}"
            status_callback_url = f"{base}/api/twilio/status/{conversation.id}"
            try:
                tw_sid, tw_token, tw_phone = await resolve_twilio_credentials(self.db, scoped_admin_id)
                twilio = TwilioProvider(
                    account_sid=tw_sid,
                    auth_token=tw_token,
                    phone_number=tw_phone,
                )
                call_result = await twilio.start_outbound_call(
                    to_number=to_number,
                    webhook_url=webhook_url,
                    status_callback=status_callback_url,
                )
            except ValueError as e:
                logger.warning(
                    "Outbound call not placed (Twilio not configured): lead_id=%s, error=%s",
                    lead_id_str,
                    e,
                )
                await self._reschedule_after_rollback(lead_id_str)
                return False

        if call_result.success:
            # Status = CALLING while dialing/ringing; CONTACTED/WAITING set by status webhook when call ends
            conversation.call_sid = call_result.call_sid
            lead.call_attempts += 1
            lead.last_call_at = datetime.utcnow()
            lead.status = LeadStatus.CALLING
            lead.next_call_at = None  # clear so we don't re-pick until status webhook sets retry (no-answer/busy/failed)
            self.db.add(lead)  # ensure lead update is flushed after earlier commit
            await self.db.commit()
            logger.info("Outbound call placed: lead_id=%s, call_sid=%s", lead_id_str, call_result.call_sid)
            await _notify_lead_listeners(lead_id_str)
            return True
        # Call failed (e.g. API error): do not mark as CONTACTED or burn call_attempts
        logger.warning(
            "Outbound call failed: lead_id=%s, error=%s",
            lead_id_str,
            getattr(call_result, "error", None),
        )
        await self._reschedule(lead)
        lead.status = LeadStatus.QUEUED
        await self.db.commit()
        await _notify_lead_listeners(lead_id_str)
        return False

    async def _reschedule(self, lead: Lead):
        """Reschedule a failed/out-of-hours call; lead shows as QUEUED for retry."""
        next_call = datetime.utcnow() + timedelta(
            minutes=settings.outbound_retry_interval_minutes
        )
        next_call = self._adjust_for_business_hours(next_call)
        lead.next_call_at = next_call
        lead.status = LeadStatus.QUEUED
        await self.db.commit()
        await _notify_lead_listeners(lead.id)

    async def _reschedule_after_rollback(self, lead_id_str: str):
        """Reschedule a lead after we rolled back (e.g. Twilio not configured)."""
        result = await self.db.execute(select(Lead).where(Lead.id == lead_id_str))
        lead = result.scalar_one_or_none()
        if lead:
            await self._reschedule(lead)

    def _is_business_hours(self) -> bool:
        """Check if current time is within business hours (uses configured timezone, same as manual calls)."""
        try:
            from zoneinfo import ZoneInfo
            from datetime import timezone as _dtz
            tz_name = (getattr(settings, "business_hours_timezone", None) or "UTC").strip()
            try:
                tz = ZoneInfo(tz_name)
            except Exception:
                tz = ZoneInfo("UTC")
            now_local = datetime.now(_dtz.utc).astimezone(tz)
        except Exception:
            now_local = datetime.utcnow()
        return settings.business_hours_start <= now_local.hour < settings.business_hours_end

    def _adjust_for_business_hours(self, dt: datetime) -> datetime:
        """Adjust a UTC datetime so it lands within business hours (uses configured timezone)."""
        try:
            from zoneinfo import ZoneInfo
            from datetime import timezone as _dtz
            tz_name = (getattr(settings, "business_hours_timezone", None) or "UTC").strip()
            try:
                tz = ZoneInfo(tz_name)
            except Exception:
                tz = ZoneInfo("UTC")
            # Convert UTC → local for hour comparisons
            dt_local = dt.replace(tzinfo=_dtz.utc).astimezone(tz)
            if dt_local.hour < settings.business_hours_start:
                dt_local = dt_local.replace(
                    hour=settings.business_hours_start, minute=0, second=0, microsecond=0
                )
            elif dt_local.hour >= settings.business_hours_end:
                dt_local = (dt_local + timedelta(days=1)).replace(
                    hour=settings.business_hours_start, minute=0, second=0, microsecond=0
                )
            # Skip weekends
            while dt_local.weekday() >= 5:  # Saturday=5, Sunday=6
                dt_local = dt_local + timedelta(days=1)
            # Convert back to UTC naive
            return dt_local.astimezone(_dtz.utc).replace(tzinfo=None)
        except Exception:
            # Fallback: original UTC-based logic
            if dt.hour < settings.business_hours_start:
                dt = dt.replace(hour=settings.business_hours_start, minute=0, second=0)
            elif dt.hour >= settings.business_hours_end:
                dt = (dt + timedelta(days=1)).replace(
                    hour=settings.business_hours_start, minute=0, second=0
                )
            while dt.weekday() >= 5:
                dt = dt + timedelta(days=1)
            return dt


async def schedule_outbound_call(lead_id: str, db: AsyncSession, delay_seconds: Optional[int] = None):
    """Schedule an outbound call. delay_seconds: use this delay (e.g. from outbound_qualified_delay_seconds)."""
    caller = OutboundCaller(db)
    await caller.schedule_call(UUID(lead_id), delay_seconds=delay_seconds)


async def process_pending_calls(db: AsyncSession):
    """
    Process all pending outbound calls.
    
    This should be run periodically (e.g., every minute) by a scheduler.
    """
    now = datetime.utcnow()
    
    # Include legacy status=qualified rows; new leads stay new/queued/etc. while is_qualified_lead tracks qualification.
    # Exclude test leads so they are never dialed or marked CONTACTED by the scheduler
    result = await db.execute(
        select(Lead).where(
            Lead.next_call_at <= now,
            Lead.next_call_at.isnot(None),
            Lead.status.in_([LeadStatus.NEW, LeadStatus.QUEUED, LeadStatus.WAITING, LeadStatus.CONTACTED, LeadStatus.QUALIFIED]),
            Lead.call_attempts < settings.outbound_max_retries,
            Lead.is_test != "true",
        )
    )
    leads = result.scalars().all()

    if not leads:
        logger.info(
            "Outbound: no leads due for call (excluded test leads; only non-test leads with next_call_at due are called)"
        )
        return

    logger.info("Outbound: %d lead(s) due for call", len(leads))
    caller = OutboundCaller(db)

    for lead in leads:
        await caller.make_call(lead.id)
        # Small delay between calls
        await asyncio.sleep(5)
