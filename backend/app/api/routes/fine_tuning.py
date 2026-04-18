"""Fine-tuning API routes."""

from datetime import datetime
from typing import Optional, List

from fastapi import APIRouter, Depends, Header, Query, HTTPException
from pydantic import BaseModel
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.database import get_db
from app.models.bot import Bot, FineTuneEntry, FineTuneStatus
from app.models.conversation import Message
from app.api.deps import require_admin_id

router = APIRouter()


# ============ Request/Response Models ============

class FineTuneEntryCreate(BaseModel):
    """Request to create a fine-tune entry."""
    bot_id: str
    source_type: str  # chat, call
    source_id: str  # message_id or recording_id
    original_query: str
    original_response: str
    improved_response: Optional[str] = None


class FineTuneEntryUpdate(BaseModel):
    """Request to update a fine-tune entry."""
    improved_response: Optional[str] = None
    status: Optional[str] = None
    reviewer_notes: Optional[str] = None


class BulkApproveRequest(BaseModel):
    """Request to bulk approve entries."""
    entry_ids: List[str]


class CreateFromMessageRequest(BaseModel):
    """Request to create fine-tune entry from a message pair."""
    message_id: str
    improved_response: Optional[str] = None


class CreateFromRecordingRequest(BaseModel):
    """Request to create fine-tune entry from a call recording transcript."""
    recording_id: str
    improved_response: Optional[str] = None


# ============ Endpoints ============

@router.get("")
async def list_fine_tune_entries(
    skip: int = 0,
    limit: int = 50,
    bot_id: Optional[str] = None,
    status: Optional[str] = None,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """List fine-tune entries for bots owned by current admin."""
    query = (
        select(FineTuneEntry)
        .options(selectinload(FineTuneEntry.bot))
        .join(Bot, FineTuneEntry.bot_id == Bot.id)
        .where(Bot.admin_id == admin_id)
        .order_by(FineTuneEntry.created_at.desc())
    )
    if bot_id:
        query = query.where(FineTuneEntry.bot_id == bot_id)
    if status:
        try:
            st = FineTuneStatus(status)
            query = query.where(FineTuneEntry.status == st)
        except ValueError:
            pass

    query = query.offset(skip).limit(limit)
    result = await db.execute(query)
    entries = result.unique().scalars().all()

    # Total count (same filters, scoped by admin)
    count_query = (
        select(func.count(FineTuneEntry.id))
        .select_from(FineTuneEntry)
        .join(Bot, FineTuneEntry.bot_id == Bot.id)
        .where(Bot.admin_id == admin_id)
    )
    if bot_id:
        count_query = count_query.where(FineTuneEntry.bot_id == bot_id)
    if status:
        try:
            st = FineTuneStatus(status)
            count_query = count_query.where(FineTuneEntry.status == st)
        except ValueError:
            pass
    count_result = await db.execute(count_query)
    total = count_result.scalar() or 0
    
    items = []
    for entry in entries:
        item = entry.to_dict()
        item["bot_name"] = entry.bot.name if entry.bot else None
        items.append(item)
    
    return {
        "items": items,
        "total": total,
    }


@router.get("/by-source")
async def get_fine_tune_entry_by_source(
    source_type: str,
    source_id: str,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Get one fine-tune entry by source; must belong to a bot owned by current admin."""
    result = await db.execute(
        select(FineTuneEntry)
        .options(selectinload(FineTuneEntry.bot))
        .join(Bot, FineTuneEntry.bot_id == Bot.id)
        .where(
            Bot.admin_id == admin_id,
            FineTuneEntry.source_type == source_type,
            FineTuneEntry.source_id == source_id,
        )
        .limit(1)
    )
    entry = result.unique().scalar_one_or_none()
    if not entry:
        raise HTTPException(status_code=404, detail="No fine-tune entry for this source")
    item = entry.to_dict()
    item["bot_name"] = entry.bot.name if entry.bot else None
    return item


@router.post("")
async def create_fine_tune_entry(
    request: FineTuneEntryCreate,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Create a new fine-tune entry (bot must belong to current admin)."""
    bot_result = await db.execute(
        select(Bot).where(Bot.id == request.bot_id, Bot.admin_id == admin_id)
    )
    if not bot_result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Bot not found")
    
    entry = FineTuneEntry(
        bot_id=request.bot_id,
        source_type=request.source_type,
        source_id=request.source_id,
        original_query=request.original_query,
        original_response=request.original_response,
        improved_response=request.improved_response,
        status=FineTuneStatus.PENDING,
    )
    
    db.add(entry)
    await db.commit()
    await db.refresh(entry)
    
    return entry.to_dict()


@router.post("/from-message")
async def create_from_message(
    request: CreateFromMessageRequest,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Create a fine-tune entry from a message (conversation must belong to current admin)."""
    from app.models.conversation import Conversation

    msg_result = await db.execute(
        select(Message).where(Message.id == request.message_id)
    )
    assistant_msg = msg_result.scalar_one_or_none()
    if not assistant_msg:
        raise HTTPException(status_code=404, detail="Message not found")
    if assistant_msg.role != "assistant":
        raise HTTPException(status_code=400, detail="Message must be from assistant")

    user_msg_result = await db.execute(
        select(Message).where(
            Message.conversation_id == assistant_msg.conversation_id,
            Message.created_at < assistant_msg.created_at,
            Message.role == "user"
        ).order_by(Message.created_at.desc()).limit(1)
    )
    user_msg = user_msg_result.scalar_one_or_none()
    if not user_msg:
        raise HTTPException(status_code=400, detail="No preceding user message found")

    conv_result = await db.execute(
        select(Conversation).where(
            Conversation.id == assistant_msg.conversation_id,
            Conversation.admin_id == admin_id,
        )
    )
    conversation = conv_result.scalar_one_or_none()
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")

    bot_id = conversation.bot_id
    if not bot_id:
        bot_result = await db.execute(select(Bot).where(Bot.admin_id == admin_id).limit(1))
        first_bot = bot_result.scalar_one_or_none()
        if not first_bot:
            raise HTTPException(
                status_code=400,
                detail="No bot found. Create a bot first to add fine-tune entries.",
            )
        bot_id = first_bot.id
    
    # Create fine-tune entry
    entry = FineTuneEntry(
        bot_id=bot_id,
        source_type="chat",
        source_id=request.message_id,
        original_query=user_msg.content,
        original_response=assistant_msg.content,
        improved_response=request.improved_response,
        status=FineTuneStatus.PENDING,
    )
    
    db.add(entry)
    await db.commit()
    await db.refresh(entry)
    
    return entry.to_dict()


@router.post("/from-recording")
async def create_from_recording(
    request: CreateFromRecordingRequest,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Create a fine-tune entry from a call recording (conversation must belong to current admin)."""
    from app.models.bot import CallRecording
    from app.models.conversation import Conversation

    rec_result = await db.execute(
        select(CallRecording).where(CallRecording.id == request.recording_id)
    )
    recording = rec_result.scalar_one_or_none()
    if not recording:
        raise HTTPException(status_code=404, detail="Recording not found")
    if not recording.transcript or not recording.transcript.strip():
        raise HTTPException(
            status_code=400,
            detail="Recording has no transcript. Run transcription first.",
        )

    conv_result = await db.execute(
        select(Conversation).where(
            Conversation.id == recording.conversation_id,
            Conversation.admin_id == admin_id,
        )
    )
    conversation = conv_result.scalar_one_or_none()
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")
    bot_id = conversation.bot_id

    if not bot_id:
        bot_result = await db.execute(select(Bot).where(Bot.admin_id == admin_id).limit(1))
        first_bot = bot_result.scalar_one_or_none()
        if not first_bot:
            raise HTTPException(
                status_code=400,
                detail="No bot found. Create a bot first to add fine-tune entries.",
            )
        bot_id = first_bot.id

    entry = FineTuneEntry(
        bot_id=bot_id,
        source_type="call",
        source_id=request.recording_id,
        original_query="Call transcript",
        original_response=recording.transcript.strip(),
        improved_response=request.improved_response,
        status=FineTuneStatus.PENDING,
    )
    db.add(entry)
    await db.commit()
    await db.refresh(entry)
    return entry.to_dict()


@router.get("/{entry_id}")
async def get_fine_tune_entry(
    entry_id: str,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Get a specific fine-tune entry (must belong to a bot owned by current admin)."""
    result = await db.execute(
        select(FineTuneEntry)
        .options(selectinload(FineTuneEntry.bot))
        .join(Bot, FineTuneEntry.bot_id == Bot.id)
        .where(FineTuneEntry.id == entry_id, Bot.admin_id == admin_id)
    )
    entry = result.unique().scalar_one_or_none()
    if not entry:
        raise HTTPException(status_code=404, detail="Entry not found")
    
    item = entry.to_dict()
    item["bot_name"] = entry.bot.name if entry.bot else None
    
    return item


@router.put("/{entry_id}")
async def update_fine_tune_entry(
    entry_id: str,
    request: FineTuneEntryUpdate,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Update a fine-tune entry (must belong to a bot owned by current admin)."""
    result = await db.execute(
        select(FineTuneEntry)
        .join(Bot, FineTuneEntry.bot_id == Bot.id)
        .where(FineTuneEntry.id == entry_id, Bot.admin_id == admin_id)
    )
    entry = result.unique().scalar_one_or_none()
    if not entry:
        raise HTTPException(status_code=404, detail="Entry not found")
    
    if request.improved_response is not None:
        entry.improved_response = request.improved_response
    
    if request.reviewer_notes is not None:
        entry.reviewer_notes = request.reviewer_notes
    
    if request.status is not None:
        try:
            new_status = FineTuneStatus(request.status)
            entry.status = new_status
            
            if new_status == FineTuneStatus.APPROVED:
                entry.approved_at = datetime.utcnow()
            elif new_status == FineTuneStatus.APPLIED:
                entry.applied_at = datetime.utcnow()
        except ValueError:
            pass
    
    await db.commit()
    await db.refresh(entry)
    
    return entry.to_dict()


@router.post("/{entry_id}/approve")
async def approve_fine_tune_entry(
    entry_id: str,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Approve a fine-tune entry (must belong to a bot owned by current admin)."""
    result = await db.execute(
        select(FineTuneEntry)
        .join(Bot, FineTuneEntry.bot_id == Bot.id)
        .where(FineTuneEntry.id == entry_id, Bot.admin_id == admin_id)
    )
    entry = result.unique().scalar_one_or_none()
    if not entry:
        raise HTTPException(status_code=404, detail="Entry not found")
    
    # Allow approval with or without improved_response; if missing, treat original as the approved response
    if not entry.improved_response or not entry.improved_response.strip():
        entry.improved_response = entry.original_response
    
    entry.status = FineTuneStatus.APPROVED
    entry.approved_at = datetime.utcnow()
    
    await db.commit()
    await db.refresh(entry)
    
    return entry.to_dict()


@router.post("/{entry_id}/reject")
async def reject_fine_tune_entry(
    entry_id: str,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Reject a fine-tune entry (must belong to a bot owned by current admin)."""
    result = await db.execute(
        select(FineTuneEntry)
        .join(Bot, FineTuneEntry.bot_id == Bot.id)
        .where(FineTuneEntry.id == entry_id, Bot.admin_id == admin_id)
    )
    entry = result.unique().scalar_one_or_none()
    if not entry:
        raise HTTPException(status_code=404, detail="Entry not found")
    
    entry.status = FineTuneStatus.REJECTED
    
    await db.commit()
    await db.refresh(entry)
    
    return entry.to_dict()


@router.delete("/{entry_id}")
async def delete_fine_tune_entry(
    entry_id: str,
    x_admin_id: Optional[str] = Header(None, alias="X-Admin-Id"),
    admin_id: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
):
    """Delete a fine-tune entry (must belong to a bot owned by current admin)."""
    resolved_admin_id = (x_admin_id or admin_id or "").strip()
    if not resolved_admin_id:
        admin_result = await db.execute(
            select(Bot.admin_id)
            .select_from(FineTuneEntry)
            .join(Bot, FineTuneEntry.bot_id == Bot.id)
            .where(FineTuneEntry.id == entry_id)
        )
        resolved_admin_id = admin_result.scalar_one_or_none()
    if not resolved_admin_id:
        raise HTTPException(status_code=401, detail="X-Admin-Id header required")

    result = await db.execute(
        select(FineTuneEntry)
        .join(Bot, FineTuneEntry.bot_id == Bot.id)
        .where(FineTuneEntry.id == entry_id, Bot.admin_id == resolved_admin_id)
    )
    entry = result.unique().scalar_one_or_none()
    if not entry:
        raise HTTPException(status_code=404, detail="Entry not found")
    
    await db.delete(entry)
    await db.commit()
    
    return {"message": "Entry deleted", "id": entry_id}


@router.post("/bulk-approve")
async def bulk_approve_entries(
    request: BulkApproveRequest,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Bulk approve multiple entries (only entries whose bot belongs to current admin)."""
    approved = []
    failed = []

    for entry_id in request.entry_ids:
        result = await db.execute(
            select(FineTuneEntry)
            .join(Bot, FineTuneEntry.bot_id == Bot.id)
            .where(FineTuneEntry.id == entry_id, Bot.admin_id == admin_id)
        )
        entry = result.unique().scalar_one_or_none()
        if entry and entry.improved_response:
            entry.status = FineTuneStatus.APPROVED
            entry.approved_at = datetime.utcnow()
            approved.append(entry_id)
        else:
            failed.append(entry_id)
    
    await db.commit()
    
    return {
        "approved": approved,
        "failed": failed,
    }


@router.get("/stats/summary")
async def get_fine_tuning_stats(
    bot_id: Optional[str] = None,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Get fine-tuning statistics for current admin's bots."""
    base_query = (
        select(func.count(FineTuneEntry.id))
        .select_from(FineTuneEntry)
        .join(Bot, FineTuneEntry.bot_id == Bot.id)
        .where(Bot.admin_id == admin_id)
    )
    if bot_id:
        base_query = base_query.where(FineTuneEntry.bot_id == bot_id)

    total = await db.execute(base_query)
    pending = await db.execute(base_query.where(FineTuneEntry.status == FineTuneStatus.PENDING))
    approved = await db.execute(base_query.where(FineTuneEntry.status == FineTuneStatus.APPROVED))
    rejected = await db.execute(base_query.where(FineTuneEntry.status == FineTuneStatus.REJECTED))
    applied = await db.execute(base_query.where(FineTuneEntry.status == FineTuneStatus.APPLIED))
    from_chat = await db.execute(base_query.where(FineTuneEntry.source_type == "chat"))
    from_call = await db.execute(base_query.where(FineTuneEntry.source_type == "call"))
    
    return {
        "total": total.scalar() or 0,
        "pending": pending.scalar() or 0,
        "approved": approved.scalar() or 0,
        "rejected": rejected.scalar() or 0,
        "applied": applied.scalar() or 0,
        "from_chat": from_chat.scalar() or 0,
        "from_call": from_call.scalar() or 0,
    }
