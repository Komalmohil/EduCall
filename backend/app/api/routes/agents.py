"""Human Agent management API routes."""

from datetime import datetime
from typing import Optional, List
import hashlib

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr
from sqlalchemy import select, func, delete, update, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.database import get_db, AsyncSessionLocal
from app.models.agent import (
    HumanAgent,
    AgentSession,
    EscalationQueue,
    bot_agents,
    CannedResponse,
    QualityRating,
    SLAEvent,
    WhisperMessage,
    AgentTransfer,
)
from app.models.bot import Bot
from app.models.conversation import (
    Conversation,
    ConversationState,
    Message,
    conversation_still_open_clause,
)
from app.api.deps import require_admin_id

router = APIRouter()


# ============ Request/Response Models ============

class AgentCreate(BaseModel):
    """Request to create a human agent."""
    name: str
    email: str
    phone_number: Optional[str] = None
    password: Optional[str] = None


class AgentUpdate(BaseModel):
    """Request to update a human agent."""
    name: Optional[str] = None
    email: Optional[str] = None
    phone_number: Optional[str] = None
    password: Optional[str] = None
    is_active: Optional[bool] = None


class AgentBotAssignment(BaseModel):
    """Request to assign bots to an agent."""
    bot_ids: List[str]


class BotAgentAssignment(BaseModel):
    """Request to assign agents to a bot."""
    agent_ids: List[str]
    primary_agent_id: Optional[str] = None


class EscalationConfigUpdate(BaseModel):
    """Request to update bot escalation configuration."""
    escalation_enabled: Optional[bool] = None
    escalation_phone_number: Optional[str] = None
    escalation_mode: Optional[str] = None
    auto_escalate_on_failure: Optional[bool] = None
    escalation_timeout_seconds: Optional[int] = None


def hash_password(password: str) -> str:
    """Simple password hashing (use bcrypt in production)."""
    return hashlib.sha256(password.encode()).hexdigest()


async def _shutdown_open_conversations_for_agent(
    db: AsyncSession, agent_id: str
) -> list[tuple[str, Optional[str]]]:
    """
    End all open conversations assigned to this agent (for deactivation).
    Returns [(conversation_id, user_chat_session_id), ...] for WebSocket notify (session before untrack).
    """
    from app.api.websocket import agent_manager

    result = await db.execute(
        select(Conversation).where(
            Conversation.assigned_agent_id == agent_id,
            conversation_still_open_clause(),
        )
    )
    convs = list(result.scalars().all())
    now = datetime.utcnow()
    pairs: list[tuple[str, Optional[str]]] = []
    for conv in convs:
        user_sid = agent_manager.get_user_session(conv.id)
        conv.state = ConversationState.ENDED
        conv.ended_at = now
        if conv.started_at:
            conv.call_duration = int((now - conv.started_at).total_seconds())
        if not conv.agent_left_at:
            conv.agent_left_at = now
        pairs.append((str(conv.id), user_sid))
    return pairs


# ============ Agent CRUD Endpoints ============

@router.get("")
async def list_agents(
    skip: int = 0,
    limit: int = 50,
    is_active: Optional[bool] = None,
    is_available: Optional[bool] = None,
    bot_id: Optional[str] = None,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """List human agents for current admin. When bot_id is set, only agents assigned to that bot."""
    query = select(HumanAgent).options(
        selectinload(HumanAgent.bots)
    ).where(HumanAgent.admin_id == admin_id)

    if bot_id:
        bot_row = await db.execute(select(Bot.id).where(Bot.id == bot_id, Bot.admin_id == admin_id))
        if bot_row.scalar_one_or_none() is None:
            raise HTTPException(status_code=404, detail="Bot not found")
        query = query.join(bot_agents, bot_agents.c.agent_id == HumanAgent.id).where(
            bot_agents.c.bot_id == bot_id
        )

    query = query.order_by(HumanAgent.name)

    if is_active is not None:
        query = query.where(HumanAgent.is_active == is_active)

    if is_available is not None:
        query = query.where(HumanAgent.is_available == is_available)

    query = query.offset(skip).limit(limit)
    result = await db.execute(query)
    agents = result.scalars().all()

    # Get active conversation counts
    items = []
    for agent in agents:
        # Count active conversations
        active_count_result = await db.execute(
            select(func.count(Conversation.id)).where(
                Conversation.assigned_agent_id == agent.id,
                conversation_still_open_clause(),
            )
        )
        active_count = active_count_result.scalar() or 0

        agent_dict = agent.to_dict(include_bots=True)
        agent_dict["active_conversations_count"] = active_count
        items.append(agent_dict)

    # Get total count (scoped)
    count_result = await db.execute(select(func.count(HumanAgent.id)).where(HumanAgent.admin_id == admin_id))
    total = count_result.scalar() or 0

    return {"items": items, "total": total}


@router.post("")
async def create_agent(
    request: AgentCreate,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Create a new human agent for the current admin."""
    if not (request.password and request.password.strip()):
        raise HTTPException(status_code=400, detail="Password is required")
    email_normalized = request.email.strip().lower()
    # Check if email already exists (case-insensitive)
    existing = await db.execute(
        select(HumanAgent).where(HumanAgent.email == email_normalized)
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Email already registered")
    agent = HumanAgent(
        admin_id=admin_id,
        name=request.name.strip(),
        email=email_normalized,
        phone_number=request.phone_number.strip() if request.phone_number else None,
        password_hash=hash_password(request.password),
    )
    
    db.add(agent)
    await db.commit()
    await db.refresh(agent)
    
    return agent.to_dict()


@router.get("/{agent_id}")
async def get_agent(
    agent_id: str,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Get a specific human agent (must belong to current admin)."""
    result = await db.execute(
        select(HumanAgent).options(
            selectinload(HumanAgent.bots)
        ).where(HumanAgent.id == agent_id, HumanAgent.admin_id == admin_id)
    )
    agent = result.scalar_one_or_none()

    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")
    
    # Get conversation stats
    total_result = await db.execute(
        select(func.count(Conversation.id)).where(
            Conversation.assigned_agent_id == agent_id
        )
    )
    total_conversations = total_result.scalar() or 0
    
    active_result = await db.execute(
        select(func.count(Conversation.id)).where(
            Conversation.assigned_agent_id == agent_id,
            conversation_still_open_clause(),
        )
    )
    active_conversations = active_result.scalar() or 0
    
    agent_dict = agent.to_dict(include_bots=True)
    agent_dict["total_conversations"] = total_conversations
    agent_dict["active_conversations_count"] = active_conversations
    
    return agent_dict


@router.put("/{agent_id}")
async def update_agent(
    agent_id: str,
    request: AgentUpdate,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Update a human agent (must belong to current admin)."""
    result = await db.execute(
        select(HumanAgent).where(HumanAgent.id == agent_id, HumanAgent.admin_id == admin_id)
    )
    agent = result.scalar_one_or_none()

    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")

    was_active = agent.is_active
    closed_session_pairs: list[tuple[str, Optional[str]]] = []
    if request.is_active is not None and request.is_active is False and was_active:
        closed_session_pairs = await _shutdown_open_conversations_for_agent(db, agent.id)

    if request.name is not None:
        agent.name = request.name
    if request.email is not None:
        email_normalized = request.email.strip().lower()
        existing = await db.execute(
            select(HumanAgent).where(
                HumanAgent.email == email_normalized,
                HumanAgent.id != agent_id
            )
        )
        if existing.scalar_one_or_none():
            raise HTTPException(status_code=400, detail="Email already in use")
        agent.email = email_normalized
    if request.phone_number is not None:
        agent.phone_number = request.phone_number
    if request.password is not None:
        agent.password_hash = hash_password(request.password)
    if request.is_active is not None:
        agent.is_active = request.is_active
    
    agent.updated_at = datetime.utcnow()
    await db.commit()
    await db.refresh(agent)

    if closed_session_pairs:
        try:
            from app.api.websocket import agent_manager, manager

            for cid, user_sid in closed_session_pairs:
                agent_manager.untrack_conversation(agent.id, cid)
                if user_sid:
                    try:
                        await manager.send_message(
                            user_sid,
                            {
                                "type": "end",
                                "summary": {
                                    "closed_reason": "agent_deactivated",
                                    "message": "This conversation was closed because the agent account was deactivated.",
                                },
                            },
                        )
                    except Exception:
                        pass
            await agent_manager.broadcast_queue_updated()
        except Exception:
            pass

    return agent.to_dict()


@router.delete("/{agent_id}")
async def delete_agent(
    agent_id: str,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Delete a human agent (must belong to current admin)."""
    result = await db.execute(
        select(HumanAgent).where(HumanAgent.id == agent_id, HumanAgent.admin_id == admin_id)
    )
    agent = result.scalar_one_or_none()

    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")
    
    # Check for active conversations
    active_result = await db.execute(
        select(func.count(Conversation.id)).where(
            Conversation.assigned_agent_id == agent_id,
            conversation_still_open_clause(),
        )
    )
    active_count = active_result.scalar() or 0
    
    if active_count > 0:
        raise HTTPException(
            status_code=400, 
            detail=f"Agent has {active_count} active conversations. Please reassign them first."
        )

    # Remove / detach rows that FK to human_agents (Postgres will block delete otherwise)
    await db.execute(delete(CannedResponse).where(CannedResponse.agent_id == agent_id))
    await db.execute(
        update(QualityRating).where(QualityRating.rated_by_id == agent_id).values(rated_by_id=None)
    )
    await db.execute(delete(QualityRating).where(QualityRating.agent_id == agent_id))
    await db.execute(update(SLAEvent).where(SLAEvent.agent_id == agent_id).values(agent_id=None))
    await db.execute(
        update(SLAEvent)
        .where(SLAEvent.acknowledged_by_id == agent_id)
        .values(acknowledged_by_id=None, acknowledged=False, acknowledged_at=None)
    )
    await db.execute(
        delete(WhisperMessage).where(
            or_(
                WhisperMessage.from_agent_id == agent_id,
                WhisperMessage.to_agent_id == agent_id,
            )
        )
    )
    await db.execute(
        delete(AgentTransfer).where(
            or_(
                AgentTransfer.from_agent_id == agent_id,
                AgentTransfer.to_agent_id == agent_id,
            )
        )
    )
    await db.execute(
        update(EscalationQueue)
        .where(EscalationQueue.assigned_agent_id == agent_id)
        .values(assigned_agent_id=None, assigned_at=None)
    )
    await db.execute(
        update(Conversation)
        .where(Conversation.assigned_agent_id == agent_id)
        .values(assigned_agent_id=None)
    )
    await db.execute(
        update(Message).where(Message.sender_agent_id == agent_id).values(sender_agent_id=None)
    )

    # Delete agent sessions
    await db.execute(delete(AgentSession).where(AgentSession.agent_id == agent_id))
    
    # Delete from bot_agents junction table
    await db.execute(delete(bot_agents).where(bot_agents.c.agent_id == agent_id))
    
    # Delete agent
    await db.delete(agent)
    await db.commit()
    
    return {"message": "Agent deleted", "id": agent_id}


# ============ Agent Bot Assignment ============

@router.get("/{agent_id}/bots")
async def get_agent_bots(
    agent_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Get bots assigned to an agent."""
    result = await db.execute(
        select(HumanAgent).options(
            selectinload(HumanAgent.bots)
        ).where(HumanAgent.id == agent_id)
    )
    agent = result.scalar_one_or_none()
    
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")
    
    return {
        "agent_id": agent_id,
        "bots": [{"id": b.id, "name": b.name} for b in agent.bots]
    }


@router.post("/{agent_id}/bots")
async def assign_bots_to_agent(
    agent_id: str,
    request: AgentBotAssignment,
    db: AsyncSession = Depends(get_db),
):
    """Assign bots to an agent."""
    result = await db.execute(
        select(HumanAgent).options(
            selectinload(HumanAgent.bots)
        ).where(HumanAgent.id == agent_id)
    )
    agent = result.scalar_one_or_none()
    
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")
    
    # Clear existing assignments
    agent.bots.clear()
    
    # Add new assignments
    for bot_id in request.bot_ids:
        bot_result = await db.execute(
            select(Bot).where(Bot.id == bot_id)
        )
        bot = bot_result.scalar_one_or_none()
        if bot:
            agent.bots.append(bot)
    
    await db.commit()
    
    return {
        "message": "Bots assigned",
        "agent_id": agent_id,
        "bot_ids": request.bot_ids
    }


# ============ Agent Conversations ============

@router.get("/{agent_id}/conversations")
async def get_agent_conversations(
    agent_id: str,
    active_only: bool = False,
    skip: int = 0,
    limit: int = 50,
    db: AsyncSession = Depends(get_db),
):
    """Get conversations assigned to an agent."""
    # Verify agent exists
    agent_result = await db.execute(
        select(HumanAgent).where(HumanAgent.id == agent_id)
    )
    if not agent_result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Agent not found")
    
    query = select(Conversation).where(
        Conversation.assigned_agent_id == agent_id
    ).order_by(Conversation.started_at.desc())
    
    if active_only:
        query = query.where(conversation_still_open_clause())
    
    query = query.offset(skip).limit(limit)
    result = await db.execute(query)
    conversations = result.scalars().all()
    
    return {
        "items": [c.to_dict() for c in conversations],
        "agent_id": agent_id,
    }


# ============ Bot Agent Management (from bot perspective) ============

@router.get("/by-bot/{bot_id}")
async def get_bot_agents(
    bot_id: str,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Get agents assigned to a bot (bot must belong to current admin)."""
    result = await db.execute(
        select(Bot).options(
            selectinload(Bot.agents)
        ).where(Bot.id == bot_id, Bot.admin_id == admin_id)
    )
    bot = result.scalar_one_or_none()
    if not bot:
        raise HTTPException(status_code=404, detail="Bot not found")
    
    # Get primary agent from junction table
    primary_result = await db.execute(
        select(bot_agents.c.agent_id).where(
            bot_agents.c.bot_id == bot_id,
            bot_agents.c.is_primary == True
        )
    )
    primary_agent_id = primary_result.scalar_one_or_none()
    
    agents = []
    for agent in bot.agents:
        agent_dict = agent.to_dict()
        agent_dict["is_primary"] = str(agent.id) == str(primary_agent_id) if primary_agent_id else False
        agents.append(agent_dict)
    
    return {
        "bot_id": bot_id,
        "agents": agents,
        "primary_agent_id": str(primary_agent_id) if primary_agent_id else None,
    }


@router.post("/by-bot/{bot_id}")
async def assign_agents_to_bot(
    bot_id: str,
    request: BotAgentAssignment,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Assign agents to a bot (bot and agents must belong to current admin)."""
    result = await db.execute(
        select(Bot).options(
            selectinload(Bot.agents)
        ).where(Bot.id == bot_id, Bot.admin_id == admin_id)
    )
    bot = result.scalar_one_or_none()
    if not bot:
        raise HTTPException(status_code=404, detail="Bot not found")

    bot.agents.clear()
    await db.flush()

    from sqlalchemy import insert
    for agent_id in request.agent_ids:
        agent_result = await db.execute(
            select(HumanAgent).where(HumanAgent.id == agent_id, HumanAgent.admin_id == admin_id)
        )
        agent = agent_result.scalar_one_or_none()
        if agent:
            is_primary = request.primary_agent_id == agent_id
            await db.execute(
                insert(bot_agents).values(
                    bot_id=bot_id,
                    agent_id=agent_id,
                    is_primary=is_primary,
                    created_at=datetime.utcnow()
                )
            )
    
    await db.commit()
    
    return {
        "message": "Agents assigned",
        "bot_id": bot_id,
        "agent_ids": request.agent_ids,
        "primary_agent_id": request.primary_agent_id,
    }


@router.put("/by-bot/{bot_id}/escalation-config")
async def update_bot_escalation_config(
    bot_id: str,
    request: EscalationConfigUpdate,
    admin_id: str = Depends(require_admin_id),
):
    """Update a bot's escalation configuration (bot must belong to current admin)."""
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(Bot).where(Bot.id == bot_id, Bot.admin_id == admin_id)
        )
        bot = result.scalar_one_or_none()
        if not bot:
            raise HTTPException(status_code=404, detail="Bot not found")

        if request.escalation_enabled is not None:
            bot.escalation_enabled = request.escalation_enabled
        # Allow clearing by sending JSON null. Only skip if field was omitted.
        fields_set = getattr(request, "model_fields_set", None) or getattr(request, "__fields_set__", set())
        if "escalation_phone_number" in fields_set:
            bot.escalation_phone_number = request.escalation_phone_number
        if request.escalation_mode is not None:
            bot.escalation_mode = request.escalation_mode
        if request.auto_escalate_on_failure is not None:
            bot.auto_escalate_on_failure = request.auto_escalate_on_failure
        if request.escalation_timeout_seconds is not None:
            bot.escalation_timeout_seconds = request.escalation_timeout_seconds

        bot.updated_at = datetime.utcnow()
        await db.commit()
        await db.refresh(bot)
        out = bot.to_dict()

    return out


# ============ Agent Stats ============

@router.get("/stats/overview")
async def get_agent_stats(
    db: AsyncSession = Depends(get_db),
):
    """Get overall agent statistics."""
    # Total agents
    total_result = await db.execute(select(func.count(HumanAgent.id)))
    total_agents = total_result.scalar() or 0
    
    # Active agents
    active_result = await db.execute(
        select(func.count(HumanAgent.id)).where(HumanAgent.is_active == True)
    )
    active_agents = active_result.scalar() or 0
    
    # Available agents (online)
    available_result = await db.execute(
        select(func.count(HumanAgent.id)).where(
            HumanAgent.is_active == True,
            HumanAgent.is_available == True
        )
    )
    available_agents = available_result.scalar() or 0
    
    # Pending escalations
    pending_result = await db.execute(
        select(func.count(EscalationQueue.id)).where(
            EscalationQueue.status == "pending"
        )
    )
    pending_escalations = pending_result.scalar() or 0
    
    # Active agent conversations
    active_convs_result = await db.execute(
        select(func.count(Conversation.id)).where(
            Conversation.control_mode == "human",
            conversation_still_open_clause(),
        )
    )
    active_agent_conversations = active_convs_result.scalar() or 0
    
    return {
        "total_agents": total_agents,
        "active_agents": active_agents,
        "available_agents": available_agents,
        "pending_escalations": pending_escalations,
        "active_agent_conversations": active_agent_conversations,
    }
