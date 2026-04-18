"""Agent Dashboard API routes for handling escalated conversations."""

import logging
from datetime import datetime
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select, func, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.database import get_db, AsyncSessionLocal
from app.models.agent import HumanAgent, AgentSession, EscalationQueue, AgentTransfer, bot_agents
from app.models.admin_user import AdminUser
from app.models.bot import Bot
from app.models.conversation import Conversation, Message, ConversationState, conversation_still_open_clause
from app.utils.datetime_iso import iso_utc

router = APIRouter()


async def get_agent_portal_counts(db: AsyncSession, agent_id: str) -> tuple[int, int]:
    """Pending queue size and active chat count for portal badges (matches GET /queue and GET /active)."""
    agent_result = await db.execute(
        select(HumanAgent).options(selectinload(HumanAgent.bots)).where(HumanAgent.id == agent_id)
    )
    agent = agent_result.scalar_one_or_none()
    if not agent:
        return (0, 0)
    bot_ids = [b.id for b in agent.bots]
    eq = select(func.count(EscalationQueue.id)).where(EscalationQueue.status == "pending")
    if bot_ids:
        eq = eq.where(
            or_(
                EscalationQueue.bot_id.in_(bot_ids),
                EscalationQueue.bot_id.is_(None),
            )
        )
    esc_n = (await db.execute(eq)).scalar() or 0
    tr_n = (
        await db.execute(
            select(func.count(AgentTransfer.id)).where(
                AgentTransfer.to_agent_id == agent_id,
                AgentTransfer.status == "pending",
            )
        )
    ).scalar() or 0
    queue_count = esc_n + tr_n
    active_n = (
        await db.execute(
            select(func.count(Conversation.id)).where(
                Conversation.assigned_agent_id == agent_id,
                conversation_still_open_clause(),
            )
        )
    ).scalar() or 0
    return (queue_count, active_n)


# ============ Request/Response Models ============

class SendMessageRequest(BaseModel):
    """Request to send a message as an agent."""
    content: str


class TakeControlRequest(BaseModel):
    """Request to take control of a conversation."""
    pass  # No additional data needed


class PassControlRequest(BaseModel):
    """Request to pass control back to AI."""
    summary: Optional[str] = None  # Optional summary for AI context


class AgentLoginRequest(BaseModel):
    """Request for agent login."""
    email: str
    password: str


# ============ Unified Login (Admin or Agent) ============
# Multi-tenant: check Admin first, then HumanAgent. Supervisor role preserved.

@router.post("/login")
async def agent_login(
    request: AgentLoginRequest,
    db: AsyncSession = Depends(get_db),
):
    """Unified login: Admin (admin_users) or Agent (human_agents). Role determined by email/password."""
    import hashlib
    email_normalized = (request.email or "").strip().lower()
    if not email_normalized or not (request.password or "").strip():
        raise HTTPException(status_code=401, detail="Invalid credentials")
    password_hash = hashlib.sha256(request.password.encode()).hexdigest()

    # 1) Check Admin first
    admin_result = await db.execute(
        select(AdminUser).where(func.lower(AdminUser.email) == email_normalized)
    )
    admin = admin_result.scalar_one_or_none()
    if admin and admin.password_hash == password_hash:
        return {
            "role": "admin",
            "admin_id": str(admin.id),
            "name": admin.name,
            "email": admin.email,
        }

    # 2) Check HumanAgent (agent or supervisor; supervisor preserved)
    result = await db.execute(
        select(HumanAgent).where(
            func.lower(HumanAgent.email) == email_normalized,
            HumanAgent.is_active == True,
        )
    )
    agent = result.scalar_one_or_none()
    if not agent:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    if not agent.password_hash:
        raise HTTPException(status_code=401, detail="Account has no password set. Reset it from Admin.")
    if agent.password_hash != password_hash:
        raise HTTPException(status_code=401, detail="Invalid credentials")

    agent.last_active_at = datetime.utcnow()
    await db.commit()

    return {
        "agent_id": str(agent.id),
        "admin_id": str(agent.admin_id) if agent.admin_id else None,
        "name": agent.name,
        "email": agent.email,
        "role": agent.role or "agent",
    }


@router.post("/status/{agent_id}")
async def update_agent_status(
    agent_id: str,
    is_available: bool,
    db: AsyncSession = Depends(get_db),
):
    """Update agent availability status."""
    result = await db.execute(
        select(HumanAgent).where(HumanAgent.id == agent_id)
    )
    agent = result.scalar_one_or_none()
    
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")
    
    agent.is_available = is_available
    agent.current_status = "available" if is_available else "offline"
    agent.last_active_at = datetime.utcnow()
    await db.commit()
    
    return {"agent_id": agent_id, "is_available": is_available}


# ============ Escalation Queue ============

@router.get("/queue")
async def get_escalation_queue(
    agent_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Get pending escalated conversations for an agent's bots (or all if agent has no bots)."""
    # Get agent's bots
    agent_result = await db.execute(
        select(HumanAgent).options(
            selectinload(HumanAgent.bots)
        ).where(HumanAgent.id == agent_id)
    )
    agent = agent_result.scalar_one_or_none()
    
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")
    
    bot_ids = [b.id for b in agent.bots]
    
    # Base: pending escalations only
    query = select(EscalationQueue).options(
        selectinload(EscalationQueue.conversation),
        selectinload(EscalationQueue.bot)
    ).where(EscalationQueue.status == "pending")
    # If agent has bots, filter to their bots or unassigned; else show all pending
    if bot_ids:
        query = query.where(
            or_(
                EscalationQueue.bot_id.in_(bot_ids),
                EscalationQueue.bot_id.is_(None)
            )
        )
    query = query.order_by(
        EscalationQueue.priority.desc(),
        EscalationQueue.created_at
    )
    
    result = await db.execute(query)
    queue_items = result.scalars().all()
    
    items = []
    for item in queue_items:
        item_dict = item.to_dict()
        if item.conversation:
            item_dict["conversation"] = item.conversation.to_dict()
            # Get last few messages for preview
            messages_result = await db.execute(
                select(Message).where(
                    Message.conversation_id == item.conversation_id
                ).order_by(Message.created_at.desc()).limit(3)
            )
            messages = messages_result.scalars().all()
            item_dict["recent_messages"] = [m.to_dict() for m in reversed(messages)]
        if item.bot:
            item_dict["bot_name"] = item.bot.name
        item_dict["source"] = "escalation"
        items.append(item_dict)

    # Include pending transfers to this agent so they appear in the same queue
    transfers_result = await db.execute(
        select(AgentTransfer).options(
            selectinload(AgentTransfer.conversation),
            selectinload(AgentTransfer.from_agent)
        ).where(
            AgentTransfer.to_agent_id == agent_id,
            AgentTransfer.status == "pending"
        ).order_by(AgentTransfer.created_at.desc())
    )
    transfers = transfers_result.scalars().all()
    for t in transfers:
        t_dict = {
            "id": f"transfer_{t.id}",
            "conversation_id": t.conversation_id,
            "transfer_id": str(t.id),
            "source": "transfer",
            "from_agent_name": t.from_agent.name if t.from_agent else None,
            "reason": t.reason,
            "status": "pending",
            "created_at": iso_utc(t.created_at),
            "bot_id": None,
            "bot_name": None,
            "priority": 0,
        }
        if t.conversation:
            t_dict["conversation"] = t.conversation.to_dict()
            messages_result = await db.execute(
                select(Message).where(
                    Message.conversation_id == t.conversation_id
                ).order_by(Message.created_at.desc()).limit(3)
            )
            messages = messages_result.scalars().all()
            t_dict["recent_messages"] = [m.to_dict() for m in reversed(messages)]
        items.append(t_dict)

    return {"items": items, "count": len(items)}


@router.get("/active")
async def get_active_conversations(agent_id: str):
    """Get agent's currently active conversations. Uses a dedicated session to avoid
    connection-pool transaction state issues (e.g. asyncpg 'manually started transaction')."""
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(Conversation).options(
                selectinload(Conversation.bot)
            ).where(
                Conversation.assigned_agent_id == agent_id,
                conversation_still_open_clause(),
            ).order_by(Conversation.started_at.desc())
        )
        conversations = result.scalars().all()

        items = []
        for conv in conversations:
            conv_dict = conv.to_dict()
            conv_dict["bot_name"] = conv.bot.name if conv.bot else None

            # Get unread message count (messages since agent joined)
            if conv.agent_joined_at:
                unread_result = await db.execute(
                    select(func.count(Message.id)).where(
                        Message.conversation_id == conv.id,
                        Message.role == "user",
                        Message.created_at > conv.agent_joined_at
                    )
                )
                conv_dict["unread_count"] = unread_result.scalar() or 0
            else:
                conv_dict["unread_count"] = 0

            # Get last message
            last_msg_result = await db.execute(
                select(Message).where(
                    Message.conversation_id == conv.id
                ).order_by(Message.created_at.desc()).limit(1)
            )
            last_msg = last_msg_result.scalar_one_or_none()
            if last_msg:
                conv_dict["last_message"] = last_msg.to_dict()

            items.append(conv_dict)

    return {"items": items, "count": len(items)}


# ============ Conversation Control ============

@router.post("/conversations/{conversation_id}/take-control")
async def take_control(
    conversation_id: str,
    agent_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Take control of a conversation from the AI."""
    # Verify agent exists
    agent_result = await db.execute(
        select(HumanAgent).where(HumanAgent.id == agent_id)
    )
    agent = agent_result.scalar_one_or_none()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")
    
    # Get conversation
    conv_result = await db.execute(
        select(Conversation).where(Conversation.id == conversation_id)
    )
    conversation = conv_result.scalar_one_or_none()
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")
    
    if conversation.control_mode == "human" and conversation.assigned_agent_id != agent_id:
        raise HTTPException(status_code=400, detail="Conversation already assigned to another agent")
    
    # Update conversation
    conversation.assigned_agent_id = agent_id
    conversation.control_mode = "human"
    conversation.agent_joined_at = datetime.utcnow()
    conversation.state = ConversationState.LISTENING
    
    # Update escalation queue if exists
    queue_result = await db.execute(
        select(EscalationQueue).where(
            EscalationQueue.conversation_id == conversation_id,
            EscalationQueue.status == "pending"
        )
    )
    queue_item = queue_result.scalar_one_or_none()
    if queue_item:
        queue_item.status = "assigned"
        queue_item.assigned_agent_id = agent_id
        queue_item.assigned_at = datetime.utcnow()
    
    # Add system message
    system_msg = Message(
        conversation_id=conversation_id,
        role="system",
        content=f"Human agent {agent.name} has joined the conversation.",
    )
    db.add(system_msg)
    
    # Update agent stats
    agent.total_conversations = (agent.total_conversations or 0) + 1
    agent.last_active_at = datetime.utcnow()
    
    await db.commit()

    # Notify other agents first so their queues refresh immediately (avoid two agents joining same chat)
    try:
        from app.api.websocket import agent_manager
        await agent_manager.broadcast_conversation_taken(conversation_id, agent_id)
        await agent_manager.broadcast_queue_updated()
    except Exception as e:
        logging.getLogger(__name__).warning("Failed to broadcast take-control to other agents: %s", e)

    # Notify the user in real time if their chat WebSocket is still open
    try:
        from app.api.websocket import agent_manager, manager
        user_session = agent_manager.get_user_session(conversation_id)
        if user_session and user_session in manager.active_connections:
            await manager.send_message(user_session, {
                "type": "agent_joined",
                "agent_name": agent.name,
                "message": f"You're now connected with {agent.name}.",
            })
    except Exception:
        pass  # User may have closed the chat; they'll see history when they reconnect

    # Return full conversation with history
    return await get_conversation_history(conversation_id, db)


@router.post("/conversations/{conversation_id}/decline")
async def decline_conversation(
    conversation_id: str,
    agent_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Decline an escalated conversation (remove from queue, return conversation to AI)."""
    agent_result = await db.execute(
        select(HumanAgent).where(HumanAgent.id == agent_id)
    )
    agent = agent_result.scalar_one_or_none()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")
    
    queue_result = await db.execute(
        select(EscalationQueue).where(
            EscalationQueue.conversation_id == conversation_id,
            EscalationQueue.status == "pending"
        )
    )
    queue_item = queue_result.scalar_one_or_none()
    if not queue_item:
        raise HTTPException(status_code=404, detail="Conversation not in queue or already handled")
    
    conv_result = await db.execute(
        select(Conversation).where(Conversation.id == conversation_id)
    )
    conversation = conv_result.scalar_one_or_none()
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")
    
    queue_item.status = "declined"
    conversation.state = ConversationState.ANSWERING
    conversation.escalated = False
    conversation.escalated_at = None
    conversation.escalation_reason = None
    
    await db.commit()
    try:
        from app.api.websocket import agent_manager

        await agent_manager.broadcast_queue_updated()
    except Exception:
        pass
    return {"message": "Conversation declined and returned to AI", "conversation_id": conversation_id}


@router.post("/conversations/{conversation_id}/pass-control")
async def pass_control(
    conversation_id: str,
    agent_id: str,
    request: PassControlRequest,
    db: AsyncSession = Depends(get_db),
):
    """Pass control of a conversation back to the AI. If the last message was from the user (unanswered), the AI will reply to it."""
    # Get conversation
    conv_result = await db.execute(
        select(Conversation).where(Conversation.id == conversation_id)
    )
    conversation = conv_result.scalar_one_or_none()
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")
    
    if conversation.assigned_agent_id != agent_id:
        raise HTTPException(status_code=403, detail="You are not assigned to this conversation")
    
    # Check if the last message is from the user (unanswered) so we can have the AI reply to it
    messages_result = await db.execute(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at)
    )
    all_messages = list(messages_result.scalars().all())
    last_user_content: Optional[str] = None
    if all_messages and all_messages[-1].role == "user":
        last_user_content = all_messages[-1].content
    
    # Get agent name for message
    agent_result = await db.execute(
        select(HumanAgent).where(HumanAgent.id == agent_id)
    )
    agent = agent_result.scalar_one_or_none()
    agent_name = agent.name if agent else "Agent"
    
    # Update conversation
    conversation.control_mode = "ai"
    conversation.agent_left_at = datetime.utcnow()
    conversation.state = ConversationState.ANSWERING
    
    # Update escalation queue
    queue_result = await db.execute(
        select(EscalationQueue).where(
            EscalationQueue.conversation_id == conversation_id
        )
    )
    queue_item = queue_result.scalar_one_or_none()
    if queue_item:
        queue_item.status = "completed"
        queue_item.completed_at = datetime.utcnow()
    
    # Add context message for AI with summary
    summary_text = request.summary or "The human agent has finished assisting the user."
    context_msg = Message(
        conversation_id=conversation_id,
        role="system",
        content=f"Human agent {agent_name} handled this conversation. Summary: {summary_text}. Please continue assisting the user with this context in mind.",
    )
    db.add(context_msg)
    
    # Add user-visible message
    user_msg = Message(
        conversation_id=conversation_id,
        role="system",
        content=f"You're now chatting with our AI assistant again. How can I continue to help you?",
    )
    db.add(user_msg)
    
    await db.commit()
    
    # If the last message was from the user (unanswered), have the AI reply to it now
    if last_user_content:
        try:
            from app.api.websocket import agent_manager, manager
            from app.core.orchestrator import ConversationOrchestrator
            from app.langfuse_ref import run_with_trace
            from app.llm.base import Message as LLMMessage

            async def send_to_user(msg: dict):
                user_session = agent_manager.get_user_session(conversation_id)
                if user_session and user_session in manager.active_connections:
                    await manager.send_message(user_session, msg)

            orchestrator = ConversationOrchestrator(conversation, db, send_to_user)
            # Load recent context (all messages except the last user message we're about to answer)
            for m in all_messages[:-1]:
                if m.role in ("user", "assistant", "agent"):
                    role = "assistant" if m.role == "agent" else m.role
                    orchestrator.messages.append(LLMMessage(role=role, content=m.content or ""))
            from app.config import settings
            await run_with_trace(
                "agent_turn",
                metadata={
                    "conversation_id": conversation_id,
                    "bot_id": str(conversation.bot_id) if conversation.bot_id else None,
                    "source": "agent_pass_control",
                    "model": settings.openai_model,
                },
                coro=orchestrator.process_user_message(
                    last_user_content,
                    {},
                    user_message_already_saved=True,
                ),
            )
        except Exception:
            pass  # User may have disconnected; AI will answer when they send next message
    
    return {"message": "Control passed to AI", "conversation_id": conversation_id}


# ============ Agent Messaging ============

@router.post("/conversations/{conversation_id}/message")
async def send_agent_message(
    conversation_id: str,
    agent_id: str,
    request: SendMessageRequest,
    db: AsyncSession = Depends(get_db),
):
    """Send a message as a human agent."""
    # Verify agent
    agent_result = await db.execute(
        select(HumanAgent).where(HumanAgent.id == agent_id)
    )
    agent = agent_result.scalar_one_or_none()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")
    
    # Verify conversation and assignment
    conv_result = await db.execute(
        select(Conversation).where(Conversation.id == conversation_id)
    )
    conversation = conv_result.scalar_one_or_none()
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")
    
    if conversation.assigned_agent_id != agent_id:
        raise HTTPException(status_code=403, detail="You are not assigned to this conversation")
    
    if conversation.control_mode != "human":
        raise HTTPException(status_code=400, detail="Conversation is not in human control mode")
    
    # Create message
    message = Message(
        conversation_id=conversation_id,
        role="agent",
        content=request.content,
        sender_agent_id=agent_id,
        sender_name=agent.name,
    )
    db.add(message)
    
    # Update conversation
    conversation.agent_messages_count = (conversation.agent_messages_count or 0) + 1
    
    # Update agent
    agent.last_active_at = datetime.utcnow()
    
    await db.commit()
    await db.refresh(message)
    
    return message.to_dict()


@router.get("/conversations/{conversation_id}/history")
async def get_conversation_history(
    conversation_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Get full conversation history with context."""
    conv_result = await db.execute(
        select(Conversation).options(
            selectinload(Conversation.bot),
            selectinload(Conversation.assigned_agent)
        ).where(Conversation.id == conversation_id)
    )
    conversation = conv_result.scalar_one_or_none()
    
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")
    
    # Get all messages (deduplicate by id so each message is only returned once)
    messages_result = await db.execute(
        select(Message).where(
            Message.conversation_id == conversation_id
        ).order_by(Message.created_at)
    )
    raw_messages = messages_result.scalars().all()
    seen_msg_ids = set()
    messages = []
    for m in raw_messages:
        mid = str(m.id)
        if mid in seen_msg_ids:
            continue
        seen_msg_ids.add(mid)
        messages.append(m)
    
    conv_dict = conversation.to_dict()
    conv_dict["bot_name"] = conversation.bot.name if conversation.bot else None
    conv_dict["agent_name"] = conversation.assigned_agent.name if conversation.assigned_agent else None
    conv_dict["messages"] = [m.to_dict() for m in messages]
    
    return conv_dict


# ============ AI Suggestion (for hybrid mode) ============

@router.post("/conversations/{conversation_id}/ai-suggestion")
async def get_ai_suggestion(
    conversation_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Get AI suggestion for what to respond (helps agent)."""
    conv_result = await db.execute(
        select(Conversation).options(
            selectinload(Conversation.bot)
        ).where(Conversation.id == conversation_id)
    )
    conversation = conv_result.scalar_one_or_none()
    
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")
    
    # Get recent messages
    messages_result = await db.execute(
        select(Message).where(
            Message.conversation_id == conversation_id
        ).order_by(Message.created_at.desc()).limit(10)
    )
    messages = list(reversed(messages_result.scalars().all()))
    
    if not messages:
        return {"suggestion": "No messages to analyze yet."}
    
    # Get the last user message
    last_user_message = None
    for msg in reversed(messages):
        if msg.role == "user":
            last_user_message = msg.content
            break
    
    if not last_user_message:
        return {"suggestion": "No user message to respond to."}
    
    # Generate AI suggestion using the bot's configuration
    from app.config import settings
    if not settings.openai_api_key:
        return {"suggestion": "AI suggestion unavailable (no API key configured)"}
    
    try:
        from openai import AsyncOpenAI
        client = AsyncOpenAI(api_key=settings.openai_api_key)
        
        # Build context
        chat_history = [
            {"role": m.role if m.role in ["user", "assistant"] else "assistant", "content": m.content}
            for m in messages[-5:]
        ]
        
        prompt = f"""You are a helpful customer support agent assistant. Based on the conversation history, suggest a helpful response to the user's last message.

Last user message: {last_user_message}

Provide a suggested response that is professional, helpful, and concise."""
        
        response = await client.chat.completions.create(
            model=settings.openai_expansion_model or settings.openai_model,
            messages=[
                {"role": "system", "content": prompt},
                *chat_history
            ],
            temperature=0.7,
            max_tokens=300,
        )
        
        suggestion = response.choices[0].message.content
        
        return {
            "suggestion": suggestion,
            "user_query": last_user_message,
        }
    except Exception as e:
        return {"suggestion": f"Error generating suggestion: {str(e)}"}


# ============ Escalation Management ============

@router.post("/escalate/{conversation_id}")
async def create_escalation(
    conversation_id: str,
    reason: Optional[str] = None,
    priority: int = 0,
    db: AsyncSession = Depends(get_db),
):
    """Create an escalation request for a conversation. Only allowed for active chats (last user message within 2 hours)."""
    # Get conversation
    conv_result = await db.execute(
        select(Conversation).where(Conversation.id == conversation_id)
    )
    conversation = conv_result.scalar_one_or_none()
    
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")
    
    # Consider chat inactive if no user message in 2 hours
    from datetime import timedelta
    cutoff = datetime.utcnow() - timedelta(hours=2)
    last_user_result = await db.execute(
        select(Message.created_at)
        .where(
            Message.conversation_id == conversation_id,
            Message.role == "user",
        )
        .order_by(Message.created_at.desc())
        .limit(1)
    )
    last_row = last_user_result.scalar_one_or_none()
    # Result can be a Row (tuple-like) or a bare datetime depending on SQLAlchemy/driver
    last_ts = None
    if last_row is not None:
        last_ts = last_row[0] if hasattr(last_row, "__getitem__") and not isinstance(last_row, datetime) else last_row
    if last_ts is None or last_ts < cutoff:
        raise HTTPException(
            status_code=400,
            detail="Conversation has been inactive for over 2 hours. Only active chats can be escalated.",
        )
    
    # Check if already in queue
    existing_result = await db.execute(
        select(EscalationQueue).where(
            EscalationQueue.conversation_id == conversation_id,
            EscalationQueue.status == "pending"
        )
    )
    if existing_result.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Conversation already in escalation queue")
    
    # Create queue entry
    queue_entry = EscalationQueue(
        conversation_id=conversation_id,
        bot_id=conversation.bot_id,
        priority=priority,
        reason=reason,
        status="pending",
    )
    db.add(queue_entry)
    
    # Update conversation
    conversation.escalated = True
    conversation.escalated_at = datetime.utcnow()
    conversation.escalation_reason = reason
    conversation.state = ConversationState.ESCALATING
    
    await db.commit()
    await db.refresh(queue_entry)

    try:
        from app.api.websocket import agent_manager
        await agent_manager.broadcast_queue_updated()
    except Exception:
        pass

    return queue_entry.to_dict()
