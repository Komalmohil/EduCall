"""Tool definitions for the conversation AI."""

import logging
from typing import List, Dict, Any, Optional

from app.llm.base import ToolDefinition

_log = logging.getLogger(__name__)


def get_conversation_tools() -> List[ToolDefinition]:
    """
    Get the list of tools available to the conversation AI.
    
    Tools allow the AI to:
    - Search the knowledge base
    - Check appointment availability
    - Book appointments
    - Store qualification answers
    - Trigger escalation
    - End conversation
    """
    return [
        ToolDefinition(
            name="search_knowledge",
            description="Search the company knowledge base for information about services, products, processes, or case studies. Use this when the user asks questions about the company.",
            parameters={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The search query to find relevant information",
                    },
                },
                "required": ["query"],
            },
        ),
        ToolDefinition(
            name="get_availability",
            description="List available slots (weekdays). Do NOT use for normal booking — book directly with the user's chosen date and time via book_appointment.",
            parameters={
                "type": "object",
                "properties": {
                    "days_ahead": {
                        "type": "integer",
                        "description": "Number of days ahead to check for availability (default: 7)",
                        "default": 7,
                    },
                },
                "required": [],
            },
        ),
        ToolDefinition(
            name="book_appointment",
            description="Book an appointment immediately. You MUST format dates as YYYY-MM-DD and time as HH:MM (24h). When the user does not specify a year, use 2026 (e.g. '12 March' -> '2026-03-12'). Pass slot_time (e.g. '2026-03-15 at 14:00') or separate date and time. If no lead is linked, pass name and email. The booking will appear in the app (Admin → Leads).",
            parameters={
                "type": "object",
                "properties": {
                    "slot_time": {
                        "type": "string",
                        "description": "Date and time in one string: YYYY-MM-DD at HH:MM (e.g. '2026-03-12 at 14:00'). Use when you have both. When user gives no year, use 2026.",
                    },
                    "date": {
                        "type": "string",
                        "description": "Date in YYYY-MM-DD only. When user says e.g. '12 March' or 'March 12' without year, use 2026-03-12. Never pass natural language like '12 March'.",
                    },
                    "time": {
                        "type": "string",
                        "description": "Time in HH:MM 24-hour format (e.g. 14:00 for 2PM). Use if not using slot_time.",
                    },
                    "name": {
                        "type": "string",
                        "description": "Full name of the person booking (required if not already known from the conversation)",
                    },
                    "email": {
                        "type": "string",
                        "description": "Email of the person booking (required if not already known from the conversation)",
                    },
                    "notes": {
                        "type": "string",
                        "description": "Optional notes about the appointment",
                    },
                },
                "required": [],
            },
        ),
        ToolDefinition(
            name="store_qualification",
            description="Store a qualification answer from the user. Use this to save information the user provides (program interest, intake, education background, budget, etc.).",
            parameters={
                "type": "object",
                "properties": {
                    "field": {
                        "type": "string",
                        "enum": [
                            # Admissions keys (preferred)
                            "program_interest",
                            "intake",
                            "education_level",
                            "graduation_year",
                            "gpa_or_percentage",
                            "test_scores",
                            "location_preference",
                            "scholarship_interest",
                            "application_stage",

                            # Legacy keys (kept for backwards compatibility)
                            "project_type",
                            "timeline",
                            "budget_range",
                            "decision_maker",
                            "team_size",
                            "tech_stack",
                            "urgency",
                            "description",
                        ],
                        "description": "The qualification field being answered",
                    },
                    "value": {
                        "type": "string",
                        "description": "The user's answer",
                    },
                },
                "required": ["field", "value"],
            },
        ),
        ToolDefinition(
            name="request_escalation",
            description="Transfer the conversation to a human agent. Only call this AFTER the user has confirmed they want to be connected (e.g. replied Yes to your offer). First ask: 'Would you like me to connect you with a team member? Reply Yes to confirm.' Do not call until they confirm.",
            parameters={
                "type": "object",
                "properties": {
                    "reason": {
                        "type": "string",
                        "description": "Reason for escalation (e.g. 'User requested human agent')",
                    },
                },
                "required": ["reason"],
            },
        ),
        ToolDefinition(
            name="end_conversation",
            description="End the conversation gracefully. Use this when the user indicates they're done or says goodbye.",
            parameters={
                "type": "object",
                "properties": {
                    "summary": {
                        "type": "string",
                        "description": "Brief summary of what was discussed",
                    },
                },
                "required": [],
            },
        ),
    ]


async def execute_tool(
    tool_name: str,
    arguments: Dict[str, Any],
    context: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Execute a tool and return the result.
    
    Args:
        tool_name: Name of the tool to execute
        arguments: Tool arguments
        context: Conversation context (db session, lead_id, etc.)
        
    Returns:
        Tool execution result
    """
    db = context.get("db")
    conversation_id = context.get("conversation_id")
    lead_id = context.get("lead_id")
    
    if tool_name == "search_knowledge":
        query = (arguments.get("query", "") or "").strip()
        if not query:
            return {"success": False, "message": "Empty query"}

        # Mongo mode (no embeddings required): use URL KB keyword search.
        # We detect Motor DB by attribute heuristics (collections via __getitem__).
        if db is not None and hasattr(db, "__getitem__") and not hasattr(db, "execute"):
            try:
                from app.rag.url_kb import search_url_kb as _mongo_search
                items = await _mongo_search(db, query=query, source="cblu", top_k=5)
                if not items:
                    return {"success": False, "message": "No relevant information found in URL knowledge base"}
                # Format similar to SQL context blocks
                context = "\n\n---\n\n".join(
                    f"[Source {i+1}: {it.get('title') or it.get('url') or 'URL'}]\n{(it.get('content') or '')}"
                    for i, it in enumerate(items)
                )
                return {"success": True, "context": context}
            except Exception as e:
                return {"success": False, "message": f"URL KB search failed: {str(e)[:120]}"}

        # SQLAlchemy mode (original RAG pipeline)
        from sqlalchemy import select
        from app.rag.retriever import get_context_for_query
        from app.models.conversation import Conversation
        from app.models.bot import Bot

        # When conversation has a bot_id (e.g. embed), use only that bot's KBs; never search all KBs.
        knowledge_base_ids = None
        if db and conversation_id:
            conv_result = await db.execute(
                select(Conversation).where(Conversation.id == conversation_id)
            )
            conv = conv_result.scalar_one_or_none()
            if conv and conv.bot_id:
                from sqlalchemy.orm import selectinload
                bot_result = await db.execute(
                    select(Bot).options(selectinload(Bot.knowledge_bases)).where(Bot.id == conv.bot_id)
                )
                bot = bot_result.scalar_one_or_none()
                if bot and getattr(bot, "knowledge_bases", None):
                    knowledge_base_ids = [str(kb.id) for kb in bot.knowledge_bases]
                else:
                    # Bot has no KBs linked: restrict to none so answers don't use other bots' KBs
                    knowledge_base_ids = []
        results = await get_context_for_query(
            query, db=db, knowledge_base_ids=knowledge_base_ids
        )

        if results:
            return {"success": True, "context": results}
        return {"success": False, "message": "No relevant information found in knowledge base"}
    
    elif tool_name == "get_availability":
        from datetime import date, timedelta
        
        days_ahead = arguments.get("days_ahead", 7)
        
        slots = []
        base_date = date.today()
        
        for day_offset in range(1, min(days_ahead + 1, 15)):
            current_date = base_date + timedelta(days=day_offset)
            if current_date.weekday() < 5:  # Weekdays only
                for hour in [10, 14, 16]:
                    slots.append(f"{current_date.isoformat()} at {hour:02d}:00")
        
        return {
            "success": True,
            "slots": slots[:12],
            "message": "Available slots (weekdays). Tell the user to pick one, or ask for their preferred date/time.",
        }
    
    elif tool_name == "book_appointment":
        slot_time = arguments.get("slot_time", "").strip()
        date_val = arguments.get("date", "").strip()
        time_val = arguments.get("time", "").strip()
        name = (arguments.get("name") or "").strip()
        email = (arguments.get("email") or "").strip()
        notes = (arguments.get("notes") or "").strip()

        # Parse date and time from slot_time if needed (e.g. "2026-02-25 at 10:00")
        if slot_time and (not date_val or not time_val):
            import re
            m = re.match(r"(\d{4}-\d{2}-\d{2})\s+at\s+(\d{1,2}):(\d{2})", slot_time)
            if m:
                date_val = date_val or m.group(1)
                h, mm = m.group(2), m.group(3)
                time_val = time_val or f"{int(h):02d}:{mm}"
            else:
                m = re.match(r"(\d{4}-\d{2}-\d{2})[T\s](\d{1,2}):(\d{2})", slot_time)
                if m:
                    date_val = date_val or m.group(1)
                    time_val = time_val or f"{int(m.group(2)):02d}:{m.group(3)}"

        # Get name/email from lead if not provided
        if (not name or not email) and db and conversation_id:
            from sqlalchemy import select
            from app.models.conversation import Conversation
            from app.models.lead import Lead
            conv_result = await db.execute(
                select(Conversation).where(Conversation.id == conversation_id)
            )
            conv = conv_result.scalar_one_or_none()
            if conv and conv.lead_id:
                lead_result = await db.execute(select(Lead).where(Lead.id == conv.lead_id))
                lead = lead_result.scalar_one_or_none()
                if lead:
                    name = name or (getattr(lead, "name", None) or "")
                    email = email or (getattr(lead, "email", None) or "")

        if not date_val or not time_val:
            return {
                "success": False,
                "error": "Missing date or time. Use slot_time (e.g. '2026-02-25 at 10:00') or provide date and time.",
            }
        if not name or not email:
            return {
                "success": False,
                "error": "Name and email are required to book. Ask the user for their full name and email, then call book_appointment again.",
            }
        import re as _re
        from app.api.routes.schedule import _parse_date
        from app.core.date_time_normalize import normalize_date_with_openai, normalize_time_with_openai
        # Strip time from date string so "12 March 1 PM" parses as "12 March" with default year (2026)
        date_only = _re.sub(r"\s+at\s+.*$", "", date_val, flags=_re.IGNORECASE).strip()
        date_only = _re.sub(r"\s+\d{1,2}(:\d{2})?\s*(am|pm)?\s*$", "", date_only, flags=_re.IGNORECASE).strip()
        if not date_only:
            date_only = date_val
        parsed_date = _parse_date(date_only)
        if not parsed_date and (date_only or "").strip():
            openai_date = await normalize_date_with_openai(date_only)
            if openai_date:
                parsed_date = _parse_date(openai_date)
                if parsed_date:
                    date_val = parsed_date.strftime("%Y-%m-%d")
        if not parsed_date:
            return {
                "success": False,
                "error": "Invalid date. Use format like 2026-03-11 or 11-03-2026 (day-month-year), or say e.g. '25 February' or 'tomorrow'.",
            }
        date_val = parsed_date.strftime("%Y-%m-%d")
        # Reject weekend before calling calendar
        if parsed_date.weekday() >= 5:
            return {
                "success": False,
                "error": "We're closed on weekends. Please choose a weekday (Monday to Friday).",
            }

        # Normalize time: try OpenAI when input looks natural (e.g. "3 pm", "10:30 AM")
        time_has_letters = any(c.isalpha() for c in (time_val or ""))
        if time_has_letters or not _re.match(r"^\d{1,2}:\d{2}$", (time_val or "").strip()):
            openai_time = await normalize_time_with_openai(time_val or "")
            if openai_time:
                time_val = openai_time
        # Rule-based fallback
        if ":" not in time_val:
            t = time_val.strip()
            if len(t) == 1:
                time_val = f"0{t}:00"
            elif len(t) == 2:
                time_val = f"{t}:00"
            elif len(t) == 3:
                time_val = f"0{t[0]}:{t[1:3]}"
            elif len(t) >= 4:
                time_val = f"{t[:2]}:{t[2:4]}"
        if ":" in time_val:
            parts = time_val.split(":", 1)
            try:
                h = int(parts[0] or 0)
                m = int(parts[1]) if len(parts) > 1 and (parts[1] or "").strip() else 0
            except ValueError:
                h, m = 0, 0
            if not (0 <= h <= 23 and 0 <= m <= 59):
                return {"success": False, "error": "Invalid time. Use e.g. 10:00 or 2:30 PM."}
            time_val = f"{h:02d}:{m:02d}"

        # Reject times outside working hours (e.g. 7 AM when we open at 9)
        from app.api.routes.schedule import is_within_working_hours
        from app.config import settings
        start_h = getattr(settings, "business_hours_start", 9)
        end_h = getattr(settings, "business_hours_end", 19)
        tz_name = getattr(settings, "business_hours_timezone", None) or "UTC"
        within, working_hours_err = is_within_working_hours(date_val, time_val, start_h, end_h, tz_name)
        if not within:
            return {"success": False, "error": working_hours_err or "Please choose a time within our working hours (e.g. 9:00 to 19:00)."}

        payload = {"name": name, "email": email, "date": date_val, "time": time_val}
        try:
            from datetime import datetime as dt
            from sqlalchemy import select
            log = _log
            from app.config import settings
            from app.api.routes.schedule import create_booking_via_calendar, create_booking_via_calendar_checked, update_lead_booking_from_voice, create_booking_record, _slot_start_utc as _schedule_slot_start_utc
            from app.models.lead import Lead, LeadStatus
            from app.models.conversation import Conversation

            admin_id = None
            if conversation_id and db:
                conv_result = await db.execute(select(Conversation).where(Conversation.id == conversation_id))
                conv = conv_result.scalar_one_or_none()
                if conv:
                    admin_id = conv.admin_id
            if db:
                success, message, booking_link = await create_booking_via_calendar_checked(db, payload, admin_id=admin_id)
            else:
                success, message, booking_link = await create_booking_via_calendar(payload, admin_id=admin_id)
            if not success:
                log.warning("Calendar booking failed: %s (payload date=%s time=%s)", message, date_val, time_val)
            if success and conversation_id and db:
                updated, _ = await update_lead_booking_from_voice(conversation_id, payload, booking_link=booking_link)
                if not updated:
                    from sqlalchemy import select
                    conv_result = await db.execute(
                        select(Conversation).where(Conversation.id == conversation_id)
                    )
                    conv = conv_result.scalar_one_or_none()
                    if conv and not conv.lead_id:
                        from app.api.routes.schedule import _slot_start_utc
                        from app.config import settings as _st
                        _tz = getattr(_st, "google_calendar_timezone", None) or "Asia/Kolkata"
                        slot_utc = _slot_start_utc(date_val, time_val, _tz)
                        lead = Lead(
                            admin_id=conv.admin_id,
                            name=name,
                            email=email,
                            phone=payload.get("phone") or "-",
                            source="chat_booking",
                            status=LeadStatus.BOOKED,
                            booking_status="confirmed",
                            booking_link=booking_link,
                            booked_at=dt.utcnow(),
                            booking_slot_start=slot_utc,
                        )
                        db.add(lead)
                        await db.flush()
                        conv.lead_id = lead.id
                        await db.commit()
                        log.info("Created lead %s from chat booking and linked to conversation %s", lead.id, conversation_id)
                        try:
                            from app.api.admin_leads_realtime import notify_leads_updated_for_lead

                            await notify_leads_updated_for_lead(str(lead.id))
                        except Exception:
                            pass
            if success and db:
                calendar_tz = getattr(settings, "google_calendar_timezone", None) or "Asia/Kolkata"
                slot_utc = _schedule_slot_start_utc(date_val, time_val, calendar_tz)
                if slot_utc:
                    lead_id_val, admin_id_val = None, None
                    if conversation_id:
                        conv_result = await db.execute(select(Conversation).where(Conversation.id == conversation_id))
                        conv = conv_result.scalar_one_or_none()
                        if conv:
                            lead_id_val, admin_id_val = conv.lead_id, conv.admin_id
                    booking_row = await create_booking_record(
                        db,
                        name=name,
                        email=email,
                        booking_slot_start_utc=slot_utc,
                        source="chat_booking",
                        lead_id=lead_id_val,
                        admin_id=admin_id_val,
                        phone=payload.get("phone"),
                        booking_link=booking_link,
                    )
                    if booking_row:
                        try:
                            await db.commit()
                        except Exception as ce:
                            log.exception("chat booking: commit bookings row failed: %s", ce)
                    else:
                        log.warning(
                            "chat booking: Google event created but bookings table row was not inserted "
                            "(date=%s time=%s lead_id=%s)",
                            date_val,
                            time_val,
                            lead_id_val,
                        )
                else:
                    log.warning(
                        "chat booking: Google event created but slot UTC missing — admin calendar will not show slot "
                        "(date=%s time=%s tz=%s)",
                        date_val,
                        time_val,
                        calendar_tz,
                    )
            if success:
                # Optional: notify manager by email (uses MANAGER_EMAIL and SMTP from env)
                manager_email = getattr(settings, "manager_email", None)
                if manager_email and str(manager_email).strip() and booking_link:
                    try:
                        from app.integrations.email import EmailService
                        svc = EmailService()
                        await svc.send_booking_confirmation(
                            to=manager_email.strip(),
                            lead_name=name,
                            booking_time=f"{date_val} at {time_val}",
                            booking_link=booking_link,
                        )
                    except Exception as email_err:
                        if log:
                            log.warning("Booking confirmation email failed: %s", email_err)
                # Chat must not show the calendar link; only say booking was confirmed.
                return {
                    "success": True,
                    "booking_id": "booked",
                    "slot": f"{date_val} at {time_val}",
                    "confirmation_message": f"Your booking is confirmed for {date_val} at {time_val}.",
                }
            return {"success": False, "error": message}
        except Exception as e:
            _log.exception("book_appointment tool failed")
            return {"success": False, "error": str(e)[:200]}
    
    elif tool_name == "store_qualification":
        field = arguments.get("field")
        value = arguments.get("value")
        
        # Store in conversation context
        if not context.get("qualification_data"):
            context["qualification_data"] = {}
        context["qualification_data"][field] = value
        
        # Update lead if exists
        if lead_id and db:
            from sqlalchemy import select
            from app.models.lead import Lead
            
            result = await db.execute(select(Lead).where(Lead.id == lead_id))
            lead = result.scalar_one_or_none()
            if lead:
                if not lead.qualification_answers:
                    lead.qualification_answers = {}
                lead.qualification_answers[field] = value
                await db.commit()
                try:
                    from app.api.admin_leads_realtime import notify_leads_updated_for_lead

                    await notify_leads_updated_for_lead(str(lead.id))
                except Exception:
                    pass
        
        return {
            "success": True,
            "field": field,
            "stored": True,
        }
    
    elif tool_name == "request_escalation":
        reason = arguments.get("reason", "User requested")
        
        return {
            "success": True,
            "action": "escalate",
            "reason": reason,
            "message": "I'll connect you with a team member right away.",
        }
    
    elif tool_name == "end_conversation":
        summary = arguments.get("summary", "")
        
        return {
            "success": True,
            "action": "end",
            "summary": summary,
        }
    
    return {
        "success": False,
        "error": f"Unknown tool: {tool_name}",
    }
