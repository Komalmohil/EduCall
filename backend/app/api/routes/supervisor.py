"""Supervisor Dashboard API for real-time monitoring of agents."""

from datetime import datetime, timedelta
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select, func, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.database import get_db
from app.models.agent import (
    HumanAgent, AgentSession, EscalationQueue, QualityRating,
    SLAEvent, AgentTransfer, WhisperMessage
)
from app.models.conversation import Conversation, Message, conversation_still_open_clause

router = APIRouter()


# ============ Real-time Agent Monitoring ============

@router.get("/agents/live")
async def get_live_agent_status(
    db: AsyncSession = Depends(get_db),
):
    """Get real-time status of all agents."""
    result = await db.execute(
        select(HumanAgent).options(
            selectinload(HumanAgent.bots)
        ).where(HumanAgent.is_active == True)
        .order_by(HumanAgent.name)
    )
    agents = result.scalars().all()
    
    agent_stats = []
    for agent in agents:
        # Get active conversations count
        active_convs_result = await db.execute(
            select(func.count(Conversation.id)).where(
                Conversation.assigned_agent_id == agent.id,
                conversation_still_open_clause(),
            )
        )
        active_conversations = active_convs_result.scalar() or 0
        
        # Get today's stats
        today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
        
        today_convs_result = await db.execute(
            select(func.count(Conversation.id)).where(
                Conversation.assigned_agent_id == agent.id,
                Conversation.agent_joined_at >= today_start
            )
        )
        today_conversations = today_convs_result.scalar() or 0
        
        # Get messages sent today
        messages_result = await db.execute(
            select(func.count(Message.id)).where(
                Message.sender_agent_id == agent.id,
                Message.created_at >= today_start
            )
        )
        messages_today = messages_result.scalar() or 0
        
        # Get pending SLA warnings
        sla_warnings_result = await db.execute(
            select(func.count(SLAEvent.id)).where(
                SLAEvent.agent_id == agent.id,
                SLAEvent.acknowledged == False,
                SLAEvent.event_type.in_(["warning", "breach"])
            )
        )
        pending_sla_issues = sla_warnings_result.scalar() or 0
        
        agent_stats.append({
            **agent.to_dict(include_bots=True),
            "active_conversations": active_conversations,
            "today_conversations": today_conversations,
            "messages_today": messages_today,
            "pending_sla_issues": pending_sla_issues,
        })
    
    # Summary stats
    total_agents = len(agents)
    available_agents = sum(1 for a in agents if a.is_available)
    busy_agents = sum(1 for a in agents if a.current_status == "busy")
    
    return {
        "agents": agent_stats,
        "summary": {
            "total": total_agents,
            "available": available_agents,
            "busy": busy_agents,
            "offline": total_agents - available_agents,
        }
    }


@router.get("/conversations/live")
async def get_live_conversations(
    db: AsyncSession = Depends(get_db),
):
    """Get all active conversations with their status."""
    result = await db.execute(
        select(Conversation).options(
            selectinload(Conversation.bot),
            selectinload(Conversation.assigned_agent)
        ).where(
            conversation_still_open_clause(),
            or_(
                Conversation.control_mode == "human",
                Conversation.state == "escalating"
            )
        ).order_by(Conversation.started_at.desc())
    )
    conversations = result.scalars().all()
    
    items = []
    for conv in conversations:
        conv_dict = conv.to_dict()
        conv_dict["bot_name"] = conv.bot.name if conv.bot else None
        conv_dict["agent_name"] = conv.assigned_agent.name if conv.assigned_agent else None
        
        # Calculate wait time
        if conv.control_mode == "human" and conv.agent_joined_at:
            conv_dict["handle_time_seconds"] = (datetime.utcnow() - conv.agent_joined_at).total_seconds()
        elif conv.escalated_at:
            conv_dict["wait_time_seconds"] = (datetime.utcnow() - conv.escalated_at).total_seconds()
        
        # Get last message
        last_msg_result = await db.execute(
            select(Message).where(
                Message.conversation_id == conv.id
            ).order_by(Message.created_at.desc()).limit(1)
        )
        last_msg = last_msg_result.scalar_one_or_none()
        if last_msg:
            conv_dict["last_message"] = {
                "role": last_msg.role,
                "content": last_msg.content[:100] + "..." if len(last_msg.content) > 100 else last_msg.content,
                "created_at": last_msg.created_at.isoformat(),
            }
        
        items.append(conv_dict)
    
    # Group by status
    in_queue = [c for c in items if c.get("control_mode") != "human"]
    active = [c for c in items if c.get("control_mode") == "human"]
    
    return {
        "in_queue": in_queue,
        "active": active,
        "total_in_queue": len(in_queue),
        "total_active": len(active),
    }


@router.get("/queue/stats")
async def get_queue_stats(
    db: AsyncSession = Depends(get_db),
):
    """Get escalation queue statistics."""
    # Current queue
    pending_result = await db.execute(
        select(func.count(EscalationQueue.id)).where(
            EscalationQueue.status == "pending"
        )
    )
    pending_count = pending_result.scalar() or 0
    
    # Average wait time for pending
    wait_times_result = await db.execute(
        select(EscalationQueue.created_at).where(
            EscalationQueue.status == "pending"
        )
    )
    wait_times = wait_times_result.scalars().all()
    avg_wait = 0
    if wait_times:
        total_wait = sum((datetime.utcnow() - wt).total_seconds() for wt in wait_times)
        avg_wait = total_wait / len(wait_times)
    
    # Longest wait
    oldest_result = await db.execute(
        select(EscalationQueue).where(
            EscalationQueue.status == "pending"
        ).order_by(EscalationQueue.created_at).limit(1)
    )
    oldest = oldest_result.scalar_one_or_none()
    longest_wait = 0
    if oldest:
        longest_wait = (datetime.utcnow() - oldest.created_at).total_seconds()
    
    # Today's stats
    today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    
    today_escalations_result = await db.execute(
        select(func.count(EscalationQueue.id)).where(
            EscalationQueue.created_at >= today_start
        )
    )
    today_escalations = today_escalations_result.scalar() or 0
    
    today_completed_result = await db.execute(
        select(func.count(EscalationQueue.id)).where(
            EscalationQueue.status == "completed",
            EscalationQueue.completed_at >= today_start
        )
    )
    today_completed = today_completed_result.scalar() or 0
    
    return {
        "pending_count": pending_count,
        "avg_wait_seconds": round(avg_wait, 0),
        "longest_wait_seconds": round(longest_wait, 0),
        "today_escalations": today_escalations,
        "today_completed": today_completed,
    }


@router.get("/sla/dashboard")
async def get_sla_dashboard(
    db: AsyncSession = Depends(get_db),
):
    """Get SLA dashboard with current violations and warnings."""
    # Active SLA issues
    result = await db.execute(
        select(SLAEvent).options(
            selectinload(SLAEvent.agent),
            selectinload(SLAEvent.conversation)
        ).where(
            SLAEvent.acknowledged == False
        ).order_by(SLAEvent.created_at.desc())
    )
    events = result.scalars().all()
    
    breaches = []
    warnings = []
    
    for event in events:
        event_dict = event.to_dict()
        event_dict["agent_name"] = event.agent.name if event.agent else None
        event_dict["conversation_session"] = event.conversation.session_id if event.conversation else None
        
        if event.event_type == "breach":
            breaches.append(event_dict)
        else:
            warnings.append(event_dict)
    
    # Today's breach count by agent
    today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    
    by_agent_result = await db.execute(
        select(
            SLAEvent.agent_id,
            func.count(SLAEvent.id)
        ).where(
            SLAEvent.event_type == "breach",
            SLAEvent.created_at >= today_start
        ).group_by(SLAEvent.agent_id)
    )
    breaches_by_agent = {row[0]: row[1] for row in by_agent_result.all() if row[0]}
    
    return {
        "active_breaches": breaches,
        "active_warnings": warnings,
        "breach_count": len(breaches),
        "warning_count": len(warnings),
        "today_breaches_by_agent": breaches_by_agent,
    }


@router.get("/performance/summary")
async def get_performance_summary(
    days: int = 7,
    db: AsyncSession = Depends(get_db),
):
    """Get performance summary for all agents."""
    cutoff = datetime.utcnow() - timedelta(days=days)
    
    # Get all agents
    agents_result = await db.execute(
        select(HumanAgent).where(HumanAgent.is_active == True)
    )
    agents = agents_result.scalars().all()
    
    performance = []
    for agent in agents:
        # Conversations handled
        convs_result = await db.execute(
            select(func.count(Conversation.id)).where(
                Conversation.assigned_agent_id == agent.id,
                Conversation.agent_joined_at >= cutoff
            )
        )
        conversations = convs_result.scalar() or 0
        
        # Messages sent
        msgs_result = await db.execute(
            select(func.count(Message.id)).where(
                Message.sender_agent_id == agent.id,
                Message.created_at >= cutoff
            )
        )
        messages = msgs_result.scalar() or 0
        
        # Quality ratings
        ratings_result = await db.execute(
            select(func.avg(QualityRating.score)).where(
                QualityRating.agent_id == agent.id,
                QualityRating.created_at >= cutoff
            )
        )
        avg_rating = ratings_result.scalar()
        
        # SLA breaches
        breaches_result = await db.execute(
            select(func.count(SLAEvent.id)).where(
                SLAEvent.agent_id == agent.id,
                SLAEvent.event_type == "breach",
                SLAEvent.created_at >= cutoff
            )
        )
        sla_breaches = breaches_result.scalar() or 0
        
        performance.append({
            "agent_id": str(agent.id),
            "agent_name": agent.name,
            "conversations": conversations,
            "messages": messages,
            "avg_rating": round(avg_rating, 2) if avg_rating else None,
            "sla_breaches": sla_breaches,
        })
    
    # Sort by conversations handled
    performance.sort(key=lambda x: x["conversations"], reverse=True)
    
    return {
        "period_days": days,
        "agents": performance,
    }


# ============ Supervisor Actions ============

@router.post("/agents/{agent_id}/force-offline")
async def force_agent_offline(
    agent_id: str,
    supervisor_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Force an agent offline (supervisor action)."""
    # Verify supervisor
    supervisor_result = await db.execute(
        select(HumanAgent).where(HumanAgent.id == supervisor_id)
    )
    supervisor = supervisor_result.scalar_one_or_none()
    
    if not supervisor or supervisor.role not in ["supervisor", "admin"]:
        raise HTTPException(status_code=403, detail="Supervisor access required")
    
    # Update agent
    agent_result = await db.execute(
        select(HumanAgent).where(HumanAgent.id == agent_id)
    )
    agent = agent_result.scalar_one_or_none()
    
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")
    
    agent.is_available = False
    agent.current_status = "offline"
    await db.commit()
    
    return {"message": f"Agent {agent.name} forced offline"}


@router.post("/conversations/{conversation_id}/reassign")
async def reassign_conversation(
    conversation_id: str,
    to_agent_id: str,
    supervisor_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Reassign a conversation to a different agent (supervisor action)."""
    # Verify supervisor
    supervisor_result = await db.execute(
        select(HumanAgent).where(HumanAgent.id == supervisor_id)
    )
    supervisor = supervisor_result.scalar_one_or_none()
    
    if not supervisor or supervisor.role not in ["supervisor", "admin"]:
        raise HTTPException(status_code=403, detail="Supervisor access required")
    
    # Get conversation
    conv_result = await db.execute(
        select(Conversation).where(Conversation.id == conversation_id)
    )
    conversation = conv_result.scalar_one_or_none()
    
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")
    
    # Get target agent
    target_result = await db.execute(
        select(HumanAgent).where(HumanAgent.id == to_agent_id)
    )
    target = target_result.scalar_one_or_none()
    
    if not target:
        raise HTTPException(status_code=404, detail="Target agent not found")
    
    old_agent_id = conversation.assigned_agent_id
    
    # Reassign
    conversation.assigned_agent_id = to_agent_id
    conversation.agent_joined_at = datetime.utcnow()
    
    # Add system message
    msg = Message(
        conversation_id=conversation_id,
        role="system",
        content=f"Conversation reassigned by supervisor to {target.name}.",
    )
    db.add(msg)
    
    # Create transfer record
    if old_agent_id:
        transfer = AgentTransfer(
            conversation_id=conversation_id,
            from_agent_id=old_agent_id,
            to_agent_id=to_agent_id,
            reason="Supervisor reassignment",
            status="completed",
            completed_at=datetime.utcnow(),
        )
        db.add(transfer)
    
    await db.commit()
    
    return {"message": f"Conversation reassigned to {target.name}"}


@router.post("/conversations/{conversation_id}/monitor")
async def start_monitoring(
    conversation_id: str,
    supervisor_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Start monitoring a conversation (for live view)."""
    # Verify supervisor
    supervisor_result = await db.execute(
        select(HumanAgent).where(HumanAgent.id == supervisor_id)
    )
    supervisor = supervisor_result.scalar_one_or_none()
    
    if not supervisor or supervisor.role not in ["supervisor", "admin"]:
        raise HTTPException(status_code=403, detail="Supervisor access required")
    
    # Get conversation with full history
    conv_result = await db.execute(
        select(Conversation).options(
            selectinload(Conversation.bot),
            selectinload(Conversation.assigned_agent)
        ).where(Conversation.id == conversation_id)
    )
    conversation = conv_result.scalar_one_or_none()
    
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")
    
    # Get messages
    messages_result = await db.execute(
        select(Message).where(
            Message.conversation_id == conversation_id
        ).order_by(Message.created_at)
    )
    messages = messages_result.scalars().all()
    
    # Get whisper messages
    whispers_result = await db.execute(
        select(WhisperMessage).where(
            WhisperMessage.conversation_id == conversation_id
        ).order_by(WhisperMessage.created_at)
    )
    whispers = whispers_result.scalars().all()
    
    conv_dict = conversation.to_dict()
    conv_dict["bot_name"] = conversation.bot.name if conversation.bot else None
    conv_dict["agent_name"] = conversation.assigned_agent.name if conversation.assigned_agent else None
    conv_dict["messages"] = [m.to_dict() for m in messages]
    conv_dict["whispers"] = [w.to_dict() for w in whispers]
    
    return conv_dict
