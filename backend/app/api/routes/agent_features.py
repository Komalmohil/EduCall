"""Agent Features API: Canned Responses, SLA, Quality Ratings, Transfers, Whisper."""

from datetime import datetime
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select, func, or_, and_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.database import get_db
from app.models.agent import (
    HumanAgent, CannedResponse, QualityRating, SLAConfig, SLAEvent,
    WhisperMessage, AgentTransfer, AgentSession, EscalationQueue,
)
from app.models.conversation import Conversation, Message

router = APIRouter()


# ============ Canned Responses ============

class CannedResponseCreate(BaseModel):
    title: str
    content: str
    shortcut: Optional[str] = None
    category: Optional[str] = None
    bot_id: Optional[str] = None
    agent_id: Optional[str] = None


class CannedResponseUpdate(BaseModel):
    title: Optional[str] = None
    content: Optional[str] = None
    shortcut: Optional[str] = None
    category: Optional[str] = None
    is_active: Optional[bool] = None
    bot_id: Optional[str] = None
    agent_id: Optional[str] = None


@router.get("/canned-responses")
async def list_canned_responses(
    agent_id: Optional[str] = None,
    bot_id: Optional[str] = None,
    category: Optional[str] = None,
    all: Optional[bool] = None,
    db: AsyncSession = Depends(get_db),
):
    """List canned responses (global, bot-specific, or agent-personal). Use all=true for admin to list all including inactive."""
    query = select(CannedResponse)
    if not all:
        query = query.where(CannedResponse.is_active == True)
    # Scope: show global (no bot/agent), or for this bot, or for this agent
    scope_conditions = [
        and_(CannedResponse.bot_id.is_(None), CannedResponse.agent_id.is_(None)),
    ]
    if bot_id:
        scope_conditions.append(CannedResponse.bot_id == bot_id)
    if agent_id:
        scope_conditions.append(CannedResponse.agent_id == agent_id)
    query = query.where(or_(*scope_conditions))

    if category:
        query = query.where(CannedResponse.category == category)

    query = query.order_by(CannedResponse.use_count.desc(), CannedResponse.title)

    result = await db.execute(query)
    responses = result.scalars().all()

    # Get unique categories in the same scope
    cat_query = select(CannedResponse.category).distinct().where(
        CannedResponse.category.isnot(None)
    ).where(or_(*scope_conditions))
    if not all:
        cat_query = cat_query.where(CannedResponse.is_active == True)
    categories_result = await db.execute(cat_query)
    categories = [c[0] for c in categories_result.all() if c[0]]

    return {
        "items": [r.to_dict() for r in responses],
        "categories": categories,
    }


def _non_empty(s: Optional[str]) -> Optional[str]:
    """Return s if non-empty, else None (for DB nullable columns)."""
    if s is None:
        return None
    t = (s or "").strip()
    return t if t else None


@router.post("/canned-responses")
async def create_canned_response(
    request: CannedResponseCreate,
    agent_id: Optional[str] = None,
    bot_id: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
):
    """Create a new canned response. agent_id and bot_id are stored so only that agent sees their responses."""
    # Prefer body, then query params; coerce empty string to None for DB
    bot_id_save = _non_empty(request.bot_id) or _non_empty(bot_id)
    agent_id_save = _non_empty(request.agent_id) or _non_empty(agent_id)
    response = CannedResponse(
        title=request.title.strip(),
        content=request.content.strip(),
        shortcut=_non_empty(request.shortcut),
        category=_non_empty(request.category),
        bot_id=bot_id_save,
        agent_id=agent_id_save,
    )
    db.add(response)
    await db.commit()
    await db.refresh(response)
    return response.to_dict()


@router.put("/canned-responses/{response_id}")
async def update_canned_response(
    response_id: str,
    request: CannedResponseUpdate,
    db: AsyncSession = Depends(get_db),
):
    """Update a canned response."""
    result = await db.execute(
        select(CannedResponse).where(CannedResponse.id == response_id)
    )
    response = result.scalar_one_or_none()
    
    if not response:
        raise HTTPException(status_code=404, detail="Canned response not found")
    
    if request.title is not None:
        response.title = request.title
    if request.content is not None:
        response.content = request.content
    if request.shortcut is not None:
        response.shortcut = request.shortcut
    if request.category is not None:
        response.category = request.category
    if request.is_active is not None:
        response.is_active = request.is_active
    if request.bot_id is not None:
        response.bot_id = request.bot_id
    if request.agent_id is not None:
        response.agent_id = request.agent_id

    response.updated_at = datetime.utcnow()
    await db.commit()
    return response.to_dict()


@router.delete("/canned-responses/{response_id}")
async def delete_canned_response(
    response_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Delete a canned response."""
    result = await db.execute(
        select(CannedResponse).where(CannedResponse.id == response_id)
    )
    response = result.scalar_one_or_none()
    
    if not response:
        raise HTTPException(status_code=404, detail="Canned response not found")
    
    await db.delete(response)
    await db.commit()
    return {"message": "Canned response deleted"}


@router.post("/canned-responses/{response_id}/use")
async def use_canned_response(
    response_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Increment usage count for a canned response."""
    result = await db.execute(
        select(CannedResponse).where(CannedResponse.id == response_id)
    )
    response = result.scalar_one_or_none()
    
    if not response:
        raise HTTPException(status_code=404, detail="Canned response not found")
    
    response.use_count = (response.use_count or 0) + 1
    await db.commit()
    return {"content": response.content, "use_count": response.use_count}


# ============ Quality Ratings ============

class QualityRatingCreate(BaseModel):
    conversation_id: str
    agent_id: str
    score: int  # 1-5
    professionalism_score: Optional[int] = None
    resolution_score: Optional[int] = None
    response_quality_score: Optional[int] = None
    feedback: Optional[str] = None
    tags: Optional[List[str]] = None


@router.post("/quality-ratings")
async def create_quality_rating(
    request: QualityRatingCreate,
    rated_by_id: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
):
    """Create a quality rating for an agent conversation."""
    if request.score < 1 or request.score > 5:
        raise HTTPException(status_code=400, detail="Score must be between 1 and 5")
    
    rating = QualityRating(
        conversation_id=request.conversation_id,
        agent_id=request.agent_id,
        rated_by_id=rated_by_id,
        score=request.score,
        professionalism_score=request.professionalism_score,
        resolution_score=request.resolution_score,
        response_quality_score=request.response_quality_score,
        feedback=request.feedback,
        tags=request.tags or [],
        rated_by_customer=rated_by_id is None,
    )
    db.add(rating)
    
    # Update agent's average rating
    agent_result = await db.execute(
        select(HumanAgent).where(HumanAgent.id == request.agent_id)
    )
    agent = agent_result.scalar_one_or_none()
    
    if agent:
        total_score = (agent.avg_quality_score or 0) * (agent.total_ratings or 0) + request.score
        agent.total_ratings = (agent.total_ratings or 0) + 1
        agent.avg_quality_score = total_score / agent.total_ratings
    
    await db.commit()
    await db.refresh(rating)
    return rating.to_dict()


@router.get("/quality-ratings")
async def list_quality_ratings(
    agent_id: Optional[str] = None,
    conversation_id: Optional[str] = None,
    min_score: Optional[int] = None,
    max_score: Optional[int] = None,
    skip: int = 0,
    limit: int = 50,
    db: AsyncSession = Depends(get_db),
):
    """List quality ratings with filters."""
    query = select(QualityRating).order_by(QualityRating.created_at.desc())
    
    if agent_id:
        query = query.where(QualityRating.agent_id == agent_id)
    if conversation_id:
        query = query.where(QualityRating.conversation_id == conversation_id)
    if min_score:
        query = query.where(QualityRating.score >= min_score)
    if max_score:
        query = query.where(QualityRating.score <= max_score)
    
    query = query.offset(skip).limit(limit)
    result = await db.execute(query)
    ratings = result.scalars().all()
    
    return {"items": [r.to_dict() for r in ratings]}


@router.get("/quality-ratings/stats/{agent_id}")
async def get_agent_quality_stats(
    agent_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Get quality statistics for an agent."""
    # Overall stats
    stats_result = await db.execute(
        select(
            func.count(QualityRating.id),
            func.avg(QualityRating.score),
            func.avg(QualityRating.professionalism_score),
            func.avg(QualityRating.resolution_score),
            func.avg(QualityRating.response_quality_score),
        ).where(QualityRating.agent_id == agent_id)
    )
    stats = stats_result.one()
    
    # Score distribution
    distribution_result = await db.execute(
        select(
            QualityRating.score,
            func.count(QualityRating.id)
        ).where(QualityRating.agent_id == agent_id)
        .group_by(QualityRating.score)
    )
    distribution = {row[0]: row[1] for row in distribution_result.all()}
    
    return {
        "total_ratings": stats[0] or 0,
        "avg_score": round(stats[1], 2) if stats[1] else None,
        "avg_professionalism": round(stats[2], 2) if stats[2] else None,
        "avg_resolution": round(stats[3], 2) if stats[3] else None,
        "avg_response_quality": round(stats[4], 2) if stats[4] else None,
        "score_distribution": distribution,
    }


# ============ SLA Configuration & Tracking ============

class SLAConfigCreate(BaseModel):
    bot_id: Optional[str] = None
    first_response_threshold: int = 60
    resolution_threshold: int = 1800
    message_response_threshold: int = 120
    high_priority_first_response: int = 30
    high_priority_resolution: int = 900
    alert_at_percentage: int = 80


@router.get("/sla/config")
async def get_sla_config(
    bot_id: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
):
    """Get SLA configuration (bot-specific or global)."""
    # Try bot-specific first
    if bot_id:
        result = await db.execute(
            select(SLAConfig).where(
                SLAConfig.bot_id == bot_id,
                SLAConfig.is_active == True
            )
        )
        config = result.scalar_one_or_none()
        if config:
            return config.to_dict()
    
    # Fall back to global
    result = await db.execute(
        select(SLAConfig).where(
            SLAConfig.bot_id.is_(None),
            SLAConfig.is_active == True
        )
    )
    config = result.scalar_one_or_none()
    
    if not config:
        # Return defaults
        return {
            "first_response_threshold": 60,
            "resolution_threshold": 1800,
            "message_response_threshold": 120,
            "high_priority_first_response": 30,
            "high_priority_resolution": 900,
            "alert_at_percentage": 80,
        }
    
    return config.to_dict()


@router.post("/sla/config")
async def create_or_update_sla_config(
    request: SLAConfigCreate,
    db: AsyncSession = Depends(get_db),
):
    """Create or update SLA configuration."""
    # Check for existing
    query = select(SLAConfig)
    if request.bot_id:
        query = query.where(SLAConfig.bot_id == request.bot_id)
    else:
        query = query.where(SLAConfig.bot_id.is_(None))
    
    result = await db.execute(query)
    config = result.scalar_one_or_none()
    
    if config:
        # Update
        config.first_response_threshold = request.first_response_threshold
        config.resolution_threshold = request.resolution_threshold
        config.message_response_threshold = request.message_response_threshold
        config.high_priority_first_response = request.high_priority_first_response
        config.high_priority_resolution = request.high_priority_resolution
        config.alert_at_percentage = request.alert_at_percentage
        config.updated_at = datetime.utcnow()
    else:
        # Create
        config = SLAConfig(
            bot_id=request.bot_id,
            first_response_threshold=request.first_response_threshold,
            resolution_threshold=request.resolution_threshold,
            message_response_threshold=request.message_response_threshold,
            high_priority_first_response=request.high_priority_first_response,
            high_priority_resolution=request.high_priority_resolution,
            alert_at_percentage=request.alert_at_percentage,
        )
        db.add(config)
    
    await db.commit()
    await db.refresh(config)
    return config.to_dict()


@router.get("/sla/events")
async def list_sla_events(
    agent_id: Optional[str] = None,
    event_type: Optional[str] = None,
    unacknowledged_only: bool = False,
    skip: int = 0,
    limit: int = 50,
    db: AsyncSession = Depends(get_db),
):
    """List SLA events (warnings and breaches)."""
    query = select(SLAEvent).order_by(SLAEvent.created_at.desc())
    
    if agent_id:
        query = query.where(SLAEvent.agent_id == agent_id)
    if event_type:
        query = query.where(SLAEvent.event_type == event_type)
    if unacknowledged_only:
        query = query.where(SLAEvent.acknowledged == False)
    
    query = query.offset(skip).limit(limit)
    result = await db.execute(query)
    events = result.scalars().all()
    
    return {"items": [e.to_dict() for e in events]}


@router.post("/sla/events/{event_id}/acknowledge")
async def acknowledge_sla_event(
    event_id: str,
    acknowledged_by_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Acknowledge an SLA event."""
    result = await db.execute(
        select(SLAEvent).where(SLAEvent.id == event_id)
    )
    event = result.scalar_one_or_none()
    
    if not event:
        raise HTTPException(status_code=404, detail="SLA event not found")
    
    event.acknowledged = True
    event.acknowledged_by_id = acknowledged_by_id
    event.acknowledged_at = datetime.utcnow()
    await db.commit()
    
    return event.to_dict()


@router.get("/sla/stats")
async def get_sla_stats(
    agent_id: Optional[str] = None,
    days: int = 7,
    db: AsyncSession = Depends(get_db),
):
    """Get SLA statistics."""
    from datetime import timedelta
    cutoff = datetime.utcnow() - timedelta(days=days)
    
    query = select(SLAEvent).where(SLAEvent.created_at >= cutoff)
    if agent_id:
        query = query.where(SLAEvent.agent_id == agent_id)
    
    result = await db.execute(query)
    events = result.scalars().all()
    
    total_breaches = sum(1 for e in events if e.event_type == "breach")
    total_warnings = sum(1 for e in events if e.event_type == "warning")
    
    by_type = {}
    for event in events:
        if event.sla_type not in by_type:
            by_type[event.sla_type] = {"breaches": 0, "warnings": 0}
        if event.event_type == "breach":
            by_type[event.sla_type]["breaches"] += 1
        else:
            by_type[event.sla_type]["warnings"] += 1
    
    return {
        "period_days": days,
        "total_breaches": total_breaches,
        "total_warnings": total_warnings,
        "by_sla_type": by_type,
    }


# ============ Agent Transfers ============

class TransferRequest(BaseModel):
    to_agent_id: str
    reason: Optional[str] = None
    notes: Optional[str] = None


@router.post("/transfers/{conversation_id}")
async def request_transfer(
    conversation_id: str,
    from_agent_id: str,
    request: TransferRequest,
    db: AsyncSession = Depends(get_db),
):
    """Request to transfer a conversation to another agent."""
    # Verify conversation and current assignment
    conv_result = await db.execute(
        select(Conversation).where(Conversation.id == conversation_id)
    )
    conversation = conv_result.scalar_one_or_none()
    
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")
    
    if conversation.assigned_agent_id != from_agent_id:
        raise HTTPException(status_code=403, detail="You are not assigned to this conversation")
    
    # Verify target agent exists and is available
    target_result = await db.execute(
        select(HumanAgent).where(HumanAgent.id == request.to_agent_id)
    )
    target_agent = target_result.scalar_one_or_none()
    
    if not target_agent:
        raise HTTPException(status_code=404, detail="Target agent not found")
    
    if not target_agent.is_active:
        raise HTTPException(status_code=400, detail="Target agent is not active")
    
    # Create transfer request
    transfer = AgentTransfer(
        conversation_id=conversation_id,
        from_agent_id=from_agent_id,
        to_agent_id=request.to_agent_id,
        reason=request.reason,
        notes=request.notes,
        status="pending",
    )
    db.add(transfer)
    await db.commit()
    await db.refresh(transfer)

    # Notify target agent so their queue updates (and they can see the transfer)
    from_agent_result = await db.execute(
        select(HumanAgent).where(HumanAgent.id == from_agent_id)
    )
    from_agent = from_agent_result.scalar_one_or_none()
    from_agent_name = from_agent.name if from_agent else "An agent"
    try:
        from app.api.websocket import agent_manager
        await agent_manager.notify_transfer_request(
            to_agent_id=request.to_agent_id,
            transfer_id=str(transfer.id),
            from_agent_name=from_agent_name,
            conversation_id=conversation_id,
        )
        await agent_manager.broadcast_queue_updated()
    except Exception:
        pass  # WebSocket optional; transfer is already saved

    return transfer.to_dict()


@router.get("/transfers/pending")
async def get_pending_transfers(
    agent_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Get pending transfer requests for an agent."""
    result = await db.execute(
        select(AgentTransfer).options(
            selectinload(AgentTransfer.conversation),
            selectinload(AgentTransfer.from_agent)
        ).where(
            AgentTransfer.to_agent_id == agent_id,
            AgentTransfer.status == "pending"
        ).order_by(AgentTransfer.created_at.desc())
    )
    transfers = result.scalars().all()
    
    items = []
    for t in transfers:
        t_dict = t.to_dict()
        t_dict["from_agent_name"] = t.from_agent.name if t.from_agent else None
        if t.conversation:
            t_dict["conversation"] = t.conversation.to_dict()
        items.append(t_dict)
    
    return {"items": items}


@router.post("/transfers/{transfer_id}/accept")
async def accept_transfer(
    transfer_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Accept a transfer request."""
    result = await db.execute(
        select(AgentTransfer).where(AgentTransfer.id == transfer_id)
    )
    transfer = result.scalar_one_or_none()
    
    if not transfer:
        raise HTTPException(status_code=404, detail="Transfer not found")
    
    if transfer.status != "pending":
        raise HTTPException(
            status_code=400,
            detail="This transfer was already accepted by another agent.",
        )
    
    # Update transfer
    transfer.status = "accepted"
    transfer.accepted_at = datetime.utcnow()
    
    # Update conversation assignment
    conv_result = await db.execute(
        select(Conversation).where(Conversation.id == transfer.conversation_id)
    )
    conversation = conv_result.scalar_one_or_none()
    
    if conversation:
        conversation.assigned_agent_id = transfer.to_agent_id
        conversation.agent_joined_at = datetime.utcnow()
        
        # Add system message
        msg = Message(
            conversation_id=conversation.id,
            role="system",
            content=f"Conversation transferred to a new agent.",
        )
        db.add(msg)
    
    transfer.status = "completed"
    transfer.completed_at = datetime.utcnow()

    # Mark escalation queue entry as assigned so it disappears from queue and other agents see it in real time
    queue_result = await db.execute(
        select(EscalationQueue).where(
            EscalationQueue.conversation_id == transfer.conversation_id,
            EscalationQueue.status == "pending",
        )
    )
    queue_item = queue_result.scalar_one_or_none()
    if queue_item:
        queue_item.status = "assigned"
        queue_item.assigned_agent_id = transfer.to_agent_id
        queue_item.assigned_at = datetime.utcnow()

    await db.commit()

    try:
        from app.api.websocket import agent_manager
        await agent_manager.broadcast_transfer_accepted(
            transfer_id=str(transfer.id),
            conversation_id=transfer.conversation_id,
            accepted_by_agent_id=transfer.to_agent_id,
        )
        await agent_manager.broadcast_conversation_taken(
            conversation_id=transfer.conversation_id,
            by_agent_id=transfer.to_agent_id,
        )
        await agent_manager.broadcast_queue_updated()
    except Exception:
        pass

    return transfer.to_dict()


@router.post("/transfers/{transfer_id}/decline")
async def decline_transfer(
    transfer_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Decline a transfer request."""
    result = await db.execute(
        select(AgentTransfer).where(AgentTransfer.id == transfer_id)
    )
    transfer = result.scalar_one_or_none()
    
    if not transfer:
        raise HTTPException(status_code=404, detail="Transfer not found")
    
    transfer.status = "declined"
    await db.commit()
    try:
        from app.api.websocket import agent_manager

        await agent_manager.broadcast_queue_updated()
    except Exception:
        pass
    return transfer.to_dict()


# ============ Whisper Messages ============

class WhisperCreate(BaseModel):
    content: str


@router.post("/whisper/{conversation_id}")
async def send_whisper(
    conversation_id: str,
    from_agent_id: str,
    to_agent_id: str,
    request: WhisperCreate,
    db: AsyncSession = Depends(get_db),
):
    """Send a whisper message (supervisor to agent)."""
    # Verify supervisor role
    from_result = await db.execute(
        select(HumanAgent).where(HumanAgent.id == from_agent_id)
    )
    from_agent = from_result.scalar_one_or_none()
    
    if not from_agent:
        raise HTTPException(status_code=404, detail="Sender agent not found")
    
    if from_agent.role not in ["supervisor", "admin"]:
        raise HTTPException(status_code=403, detail="Only supervisors can send whisper messages")
    
    # Create whisper
    whisper = WhisperMessage(
        conversation_id=conversation_id,
        from_agent_id=from_agent_id,
        to_agent_id=to_agent_id,
        content=request.content,
    )
    db.add(whisper)
    await db.commit()
    await db.refresh(whisper)
    
    return whisper.to_dict()


@router.get("/whisper/{conversation_id}")
async def get_whispers(
    conversation_id: str,
    agent_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Get whisper messages for a conversation."""
    result = await db.execute(
        select(WhisperMessage).options(
            selectinload(WhisperMessage.from_agent)
        ).where(
            WhisperMessage.conversation_id == conversation_id,
            WhisperMessage.to_agent_id == agent_id
        ).order_by(WhisperMessage.created_at)
    )
    whispers = result.scalars().all()
    
    items = []
    for w in whispers:
        w_dict = w.to_dict()
        w_dict["from_agent_name"] = w.from_agent.name if w.from_agent else None
        items.append(w_dict)
    
    return {"items": items}


@router.post("/whisper/{whisper_id}/read")
async def mark_whisper_read(
    whisper_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Mark a whisper as read."""
    result = await db.execute(
        select(WhisperMessage).where(WhisperMessage.id == whisper_id)
    )
    whisper = result.scalar_one_or_none()
    
    if not whisper:
        raise HTTPException(status_code=404, detail="Whisper not found")
    
    whisper.is_read = True
    whisper.read_at = datetime.utcnow()
    await db.commit()
    
    return whisper.to_dict()


@router.get("/whisper/unread-count")
async def get_unread_whisper_count(
    agent_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Get count of unread whispers for an agent."""
    result = await db.execute(
        select(func.count(WhisperMessage.id)).where(
            WhisperMessage.to_agent_id == agent_id,
            WhisperMessage.is_read == False
        )
    )
    count = result.scalar() or 0
    return {"unread_count": count}
    