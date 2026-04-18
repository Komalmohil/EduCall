"""Bot management API routes."""

from datetime import datetime
from typing import Optional, List
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select, func, insert, delete, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from uuid import UUID
import traceback
from app.db.database import get_db
from app.api.deps import require_admin_id
from app.models.bot import (
    Bot, BotPrompt, KnowledgeBase, FineTuneEntry,
    BotPersonality, BotModel, FallbackAction, PromptType,
    DEFAULT_PROMPTS, FineTuneStatus,
    bot_knowledge_bases,
)
from app.models.conversation import Conversation
from app.models.agent import bot_agents, EscalationQueue, CannedResponse, SLAConfig

router = APIRouter()


# ============ Request/Response Models ============

class BotCreate(BaseModel):
    """Request to create a bot."""
    name: str
    description: Optional[str] = None
    nickname: Optional[str] = None
    organization_name: Optional[str] = None
    avatar_url: Optional[str] = None
    personality: str = "customer_support"
    model: str = "gpt-4o-mini"
    temperature: float = 0.7
    language: str = "auto"
    fallback_action: str = "contact_support"
    fallback_contact: Optional[str] = None
    knowledge_base_ids: Optional[List[str]] = None


class BotUpdate(BaseModel):
    """Request to update a bot."""
    name: Optional[str] = None
    description: Optional[str] = None
    nickname: Optional[str] = None
    organization_name: Optional[str] = None
    avatar_url: Optional[str] = None
    personality: Optional[str] = None
    model: Optional[str] = None
    temperature: Optional[float] = None
    language: Optional[str] = None
    fallback_action: Optional[str] = None
    fallback_contact: Optional[str] = None
    is_active: Optional[bool] = None
    is_default_for_calls: Optional[bool] = None


class PromptUpdate(BaseModel):
    """Request to update a bot prompt."""
    content: str
    is_active: bool = True


class PromptBulkUpdate(BaseModel):
    """Request to update multiple prompts at once."""
    prompts: dict  # {prompt_type: content}


class KnowledgeBaseLinkRequest(BaseModel):
    """Request to link knowledge bases to a bot."""
    knowledge_base_ids: List[str]


class BotTestRequest(BaseModel):
    """Request to test a bot."""
    query: str


class BotResponse(BaseModel):
    """Bot response model."""
    id: str
    name: str
    description: Optional[str]
    nickname: Optional[str]
    organization_name: Optional[str]
    personality: str
    model: str
    temperature: float
    language: str
    fallback_action: str
    fallback_contact: Optional[str]
    is_active: bool
    is_default_for_calls: bool
    last_trained_at: Optional[str]
    created_at: str
    updated_at: Optional[str]
    knowledge_base_count: int = 0
    conversation_count: int = 0


# ============ Bot CRUD Endpoints ============

@router.get("")
async def list_bots(
    skip: int = 0,
    limit: int = 50,
    is_active: Optional[bool] = None,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """List bots scoped to current admin."""
    query = select(Bot).options(
        selectinload(Bot.knowledge_bases)
    ).where(Bot.admin_id == admin_id).order_by(Bot.created_at.desc())

    if is_active is not None:
        query = query.where(Bot.is_active == is_active)

    query = query.offset(skip).limit(limit)
    result = await db.execute(query)
    bots = result.scalars().all()

    # Get conversation counts
    items = []
    for bot in bots:
        conv_count_result = await db.execute(
            select(func.count(Conversation.id)).where(Conversation.bot_id == bot.id)
        )
        conv_count = conv_count_result.scalar() or 0

        bot_dict = bot.to_dict(include_knowledge_bases=True)
        bot_dict["conversation_count"] = conv_count
        bot_dict["knowledge_base_count"] = len(bot.knowledge_bases)
        items.append(bot_dict)

    # Get total (scoped)
    count_result = await db.execute(select(func.count(Bot.id)).where(Bot.admin_id == admin_id))
    total = count_result.scalar() or 0

    return {"items": items, "total": total}


@router.post("")
async def create_bot(
    request: BotCreate,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Create a new bot for the current admin."""
    try:
        # ---- Enum Mapping ----
        try:
            personality = BotPersonality(request.personality)
        except ValueError:
            personality = BotPersonality.CUSTOMER_SUPPORT

        try:
            model = BotModel(request.model)
        except ValueError:
            model = BotModel.GPT_4O_MINI

        try:
            fallback_action = FallbackAction(request.fallback_action)
        except ValueError:
            fallback_action = FallbackAction.CONTACT_SUPPORT

        # ---- Create Bot (scoped to admin) ----
        bot = Bot(
            admin_id=admin_id,
            name=request.name,
            description=request.description,
            nickname=request.nickname,
            organization_name=request.organization_name,
            avatar_url=request.avatar_url,
            personality=personality,
            model=model,
            temperature=request.temperature,
            language=request.language,
            fallback_action=fallback_action,
            fallback_contact=request.fallback_contact,
        )

        db.add(bot)

        # ---- Flush so bot gets an ID before we need it for junction table ----
        # Required for bot_knowledge_bases.bot_id; avoids greenlet/async errors when linking KBs.
        await db.flush()

        # ---- Create Default Prompts ----
        default_prompts = DEFAULT_PROMPTS.get(
            personality,
            DEFAULT_PROMPTS[BotPersonality.CUSTOMER_SUPPORT],
        )

        for prompt_type, content in default_prompts.items():
            formatted_content = content.replace(
                "{organization_name}",
                request.organization_name or "our company",
            )

            prompt = BotPrompt(
                bot_id=bot.id,  # Use bot_id after flush so we don't touch relationship in async context
                prompt_type=prompt_type,
                content=formatted_content,
                is_active=True,
            )
            db.add(prompt)

        # ---- Attach Knowledge Bases via junction table (avoids async greenlet error) ----
        # Assigning bot.knowledge_bases = [...] triggers relationship sync/back_populates and can
        # cause "greenlet_spawn has not been called" in async SQLAlchemy. Insert junction rows explicitly.
        if request.knowledge_base_ids:
            kb_ids = [str(kb_id) for kb_id in request.knowledge_base_ids]
            result = await db.execute(
                select(KnowledgeBase).where(KnowledgeBase.id.in_(kb_ids))
            )
            knowledge_bases = result.scalars().all()

            if len(knowledge_bases) != len(kb_ids):
                raise HTTPException(status_code=404, detail="One or more knowledge bases not found")

            for kb in knowledge_bases:
                await db.execute(
                    insert(bot_knowledge_bases).values(bot_id=bot.id, knowledge_base_id=kb.id),
                )

        # ---- Commit Transaction ----
        await db.commit()
        bot_id = bot.id

        # ---- Reload Bot with Relationships ----
        result = await db.execute(
            select(Bot)
            .options(
                selectinload(Bot.knowledge_bases),
                selectinload(Bot.prompts)
            )
            .where(Bot.id == bot_id)
        )
        bot_loaded = result.scalar_one()

        # Now to_dict() is safe
        data = bot_loaded.to_dict(
            include_prompts=True,  # Now safe!
            include_knowledge_bases=True,
        )
        return data

    except Exception as e:
        await db.rollback()
        print("CREATE BOT ERROR:")
        traceback.print_exc()
        raise HTTPException(
            status_code=500,
            detail=str(e)
        )

# @router.post("")
# async def create_bot(
#     request: BotCreate,
#     db: AsyncSession = Depends(get_db),
# ):
#     """Create a new bot."""
#     # Map string enums to actual enums
#     try:
#         personality = BotPersonality(request.personality)
#     except ValueError:
#         personality = BotPersonality.CUSTOMER_SUPPORT
    
#     try:
#         model = BotModel(request.model)
#     except ValueError:
#         model = BotModel.GPT_4O_MINI
    
#     try:
#         fallback_action = FallbackAction(request.fallback_action)
#     except ValueError:
#         fallback_action = FallbackAction.CONTACT_SUPPORT
    
#     bot = Bot(
#         name=request.name,
#         description=request.description,
#         nickname=request.nickname,
#         organization_name=request.organization_name,
#         avatar_url=request.avatar_url,
#         personality=personality,
#         model=model,
#         temperature=request.temperature,
#         language=request.language,
#         fallback_action=fallback_action,
#         fallback_contact=request.fallback_contact,
#     )
    
#     db.add(bot)
#     await db.flush()  # Get the bot ID
    
#     # Create default prompts based on personality
#     default_prompts = DEFAULT_PROMPTS.get(personality, DEFAULT_PROMPTS[BotPersonality.CUSTOMER_SUPPORT])
#     for prompt_type, content in default_prompts.items():
#         # Replace placeholders
#         formatted_content = content.replace("{organization_name}", request.organization_name or "our company")
        
#         prompt = BotPrompt(
#             bot_id=bot.id,
#             prompt_type=prompt_type,
#             content=formatted_content,
#             is_active=True,
#         )
#         db.add(prompt)
    
#     # Link knowledge bases if provided
#     if request.knowledge_base_ids:
#         for kb_id in request.knowledge_base_ids:
#             kb_result = await db.execute(
#                 select(KnowledgeBase).where(KnowledgeBase.id == kb_id)
#             )
#             kb = kb_result.scalar_one_or_none()
#             if kb:
#                 bot.knowledge_bases.append(kb)
    
#     await db.commit()
#     # Bot.prompts is lazy="dynamic" so selectinload isn't supported; load prompts and kbs explicitly
#     result = await db.execute(
#         select(Bot).options(selectinload(Bot.knowledge_bases)).where(Bot.id == bot.id)
#     )
#     bot_loaded = result.scalar_one()
#     prompts_result = await db.execute(select(BotPrompt).where(BotPrompt.bot_id == bot.id))
#     prompts_list = list(prompts_result.scalars().all())
#     data = bot_loaded.to_dict(include_prompts=False, include_knowledge_bases=True)
#     data["prompts"] = [p.to_dict() for p in prompts_list]
#     return data


@router.get("/{bot_id}")
async def get_bot(
    bot_id: str,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Get a specific bot with all details (must belong to current admin)."""
    result = await db.execute(
        select(Bot).options(selectinload(Bot.knowledge_bases)).where(Bot.id == bot_id, Bot.admin_id == admin_id)
    )
    bot = result.scalar_one_or_none()

    if not bot:
        raise HTTPException(status_code=404, detail="Bot not found")
    
    # Bot.prompts is lazy="dynamic" so load prompts with a separate query
    prompts_result = await db.execute(select(BotPrompt).where(BotPrompt.bot_id == bot_id))
    prompts_list = list(prompts_result.scalars().all())
    
    # Get conversation count
    conv_count_result = await db.execute(
        select(func.count(Conversation.id)).where(Conversation.bot_id == bot_id)
    )
    conv_count = conv_count_result.scalar() or 0
    
    bot_dict = bot.to_dict(include_prompts=False, include_knowledge_bases=True)
    bot_dict["prompts"] = [p.to_dict() for p in prompts_list]
    bot_dict["conversation_count"] = conv_count
    
    return bot_dict


@router.put("/{bot_id}")
async def update_bot(
    bot_id: str,
    request: BotUpdate,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Update a bot (must belong to current admin)."""
    result = await db.execute(
        select(Bot).where(Bot.id == bot_id, Bot.admin_id == admin_id)
    )
    bot = result.scalar_one_or_none()

    if not bot:
        raise HTTPException(status_code=404, detail="Bot not found")
    
    # Update fields
    if request.name is not None:
        bot.name = request.name
    if request.description is not None:
        bot.description = request.description
    if request.nickname is not None:
        bot.nickname = request.nickname
    if request.organization_name is not None:
        bot.organization_name = request.organization_name
    if request.avatar_url is not None:
        bot.avatar_url = request.avatar_url
    if request.personality is not None:
        try:
            bot.personality = BotPersonality(request.personality)
        except ValueError:
            pass
    if request.model is not None:
        try:
            bot.model = BotModel(request.model)
        except ValueError:
            pass
    if request.temperature is not None:
        bot.temperature = request.temperature
    if request.language is not None:
        bot.language = request.language
    if request.fallback_action is not None:
        try:
            bot.fallback_action = FallbackAction(request.fallback_action)
        except ValueError:
            pass
    if request.fallback_contact is not None:
        bot.fallback_contact = request.fallback_contact
    if request.is_active is not None:
        bot.is_active = request.is_active
    if request.is_default_for_calls is not None:
        # If setting as default, unset other defaults
        if request.is_default_for_calls:
            await db.execute(
                select(Bot).where(Bot.is_default_for_calls == True)
            )
            # Reset all other bots
            from sqlalchemy import update
            await db.execute(
                update(Bot).where(Bot.id != bot_id).values(is_default_for_calls=False)
            )
        bot.is_default_for_calls = request.is_default_for_calls
    
    bot.updated_at = datetime.utcnow()
    await db.commit()
    await db.refresh(bot)
    
    return bot.to_dict()

@router.delete("/{bot_id}")
async def delete_bot(
    bot_id: str,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Delete a bot (must belong to current admin)."""
    try:
        # Use unique() because Bot has lazy="joined" relationships (e.g. knowledge_bases);
        # otherwise Result contains duplicate rows and scalar_one_or_none() raises.
        result = await db.execute(
            select(Bot).where(Bot.id == bot_id, Bot.admin_id == admin_id)
        )
        bot = result.unique().scalar_one_or_none()

        if not bot:
            raise HTTPException(status_code=404, detail="Bot not found")

        # Delete prompts
        await db.execute(delete(BotPrompt).where(BotPrompt.bot_id == bot_id))

        # Delete fine-tune entries
        await db.execute(delete(FineTuneEntry).where(FineTuneEntry.bot_id == bot_id))

        # Clear many-to-many junction tables first so DB FK constraints are satisfied.
        await db.execute(
            delete(bot_knowledge_bases).where(bot_knowledge_bases.c.bot_id == bot_id)
        )
        await db.execute(
            delete(bot_agents).where(bot_agents.c.bot_id == bot_id)
        )

        # Null out bot_id on dependent rows so we can delete the bot without FK violation.
        await db.execute(
            update(Conversation).where(Conversation.bot_id == bot_id).values(bot_id=None)
        )
        await db.execute(
            update(EscalationQueue).where(EscalationQueue.bot_id == bot_id).values(bot_id=None)
        )
        await db.execute(
            update(CannedResponse).where(CannedResponse.bot_id == bot_id).values(bot_id=None)
        )
        await db.execute(
            update(SLAConfig).where(SLAConfig.bot_id == bot_id).values(bot_id=None)
        )

        # Delete the bot row by query instead of db.delete(bot). Using the loaded 'bot' instance
        # can make SQLAlchemy sync relationships (e.g. knowledge_bases, agents) and trigger
        # greenlet/async errors. Deleting by ID avoids touching the instance.
        await db.execute(delete(Bot).where(Bot.id == bot_id))
        await db.commit()

        return {"message": "Bot deleted", "id": bot_id}
    except HTTPException:
        raise
    except Exception as e:
        await db.rollback()
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Delete failed: {str(e)}")

# ============ Prompt Management ============
@router.get("/{bot_id}/prompts")
async def get_bot_prompts(
    bot_id: str,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Get all prompts for a bot (bot must belong to current admin)."""
    result = await db.execute(
        select(Bot).where(Bot.id == bot_id, Bot.admin_id == admin_id)
    )
    bot = result.scalar_one_or_none()
    if not bot:
        raise HTTPException(status_code=404, detail="Bot not found")
    
    prompts_result = await db.execute(
        select(BotPrompt).where(BotPrompt.bot_id == bot_id)
    )
    prompts = prompts_result.scalars().all()
    
    # Organize by prompt type. Use safe key and manual dict to avoid 500 when DB returns
    # prompt_type as string (e.g. SQLite) instead of Enum - .value would raise AttributeError.
    prompts_dict = {}
    for prompt in prompts:
        # Safe key/value: enum has .value; SQLite (and some drivers) can return plain string.
        prompt_type_str = getattr(prompt.prompt_type, "value", None) or str(prompt.prompt_type)
        # Build dict manually (same shape as BotPrompt.to_dict()) so we never call .value
        # on prompt_type inside to_dict(), which would 500 if prompt_type is a string.
        prompts_dict[prompt_type_str] = {
            "id": str(prompt.id),
            "bot_id": str(prompt.bot_id),
            "prompt_type": prompt_type_str,
            "content": prompt.content,
            "is_active": prompt.is_active,
            "created_at": prompt.created_at.isoformat() if prompt.created_at else None,
            "updated_at": prompt.updated_at.isoformat() if prompt.updated_at else None,
        }
        # Original (removed): prompts_dict[prompt.prompt_type.value] = prompt.to_dict()
        # Why changed: prompt_type from DB can be string; .value and to_dict()'s .value then raise.
    
    return {"bot_id": bot_id, "prompts": prompts_dict}

# @router.get("/{bot_id}/prompts")
# async def get_bot_prompts(
#     bot_id: str,
#     db: AsyncSession = Depends(get_db),
# ):
#     """Get all prompts for a bot."""
#     result = await db.execute(
#         select(Bot).where(Bot.id == bot_id)
#     )
#     bot = result.scalar_one_or_none()
    
#     if not bot:
#         raise HTTPException(status_code=404, detail="Bot not found")
    
#     prompts_result = await db.execute(
#         select(BotPrompt).where(BotPrompt.bot_id == bot_id)
#     )
#     prompts = prompts_result.scalars().all()
    
#     # Organize by prompt type
#     prompts_dict = {}
#     for prompt in prompts:
#         prompts_dict[prompt.prompt_type.value] = prompt.to_dict()
    
#     return {"bot_id": bot_id, "prompts": prompts_dict}


@router.put("/{bot_id}/prompts/{prompt_type}")
async def update_bot_prompt(
    bot_id: str,
    prompt_type: str,
    request: PromptUpdate,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Update a specific prompt for a bot (bot must belong to current admin)."""
    result = await db.execute(
        select(Bot).where(Bot.id == bot_id, Bot.admin_id == admin_id)
    )
    bot = result.scalar_one_or_none()
    if not bot:
        raise HTTPException(status_code=404, detail="Bot not found")
    
    try:
        ptype = PromptType(prompt_type)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Invalid prompt type: {prompt_type}")
    
    # Find or create prompt
    prompt_result = await db.execute(
        select(BotPrompt).where(
            BotPrompt.bot_id == bot_id,
            BotPrompt.prompt_type == ptype
        )
    )
    prompt = prompt_result.scalar_one_or_none()
    
    if prompt:
        prompt.content = request.content
        prompt.is_active = request.is_active
        prompt.updated_at = datetime.utcnow()
    else:
        prompt = BotPrompt(
            bot_id=bot_id,
            prompt_type=ptype,
            content=request.content,
            is_active=request.is_active,
        )
        db.add(prompt)
    
    await db.commit()
    await db.refresh(prompt)
    
    return prompt.to_dict()


@router.put("/{bot_id}/prompts")
async def update_bot_prompts_bulk(
    bot_id: str,
    request: PromptBulkUpdate,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Update multiple prompts at once (bot must belong to current admin)."""
    result = await db.execute(
        select(Bot).where(Bot.id == bot_id, Bot.admin_id == admin_id)
    )
    bot = result.scalar_one_or_none()
    if not bot:
        raise HTTPException(status_code=404, detail="Bot not found")
    
    updated = []
    for prompt_type_str, content in request.prompts.items():
        try:
            ptype = PromptType(prompt_type_str)
        except ValueError:
            continue
        
        prompt_result = await db.execute(
            select(BotPrompt).where(
                BotPrompt.bot_id == bot_id,
                BotPrompt.prompt_type == ptype
            )
        )
        prompt = prompt_result.scalar_one_or_none()
        
        if prompt:
            prompt.content = content
            prompt.updated_at = datetime.utcnow()
        else:
            prompt = BotPrompt(
                bot_id=bot_id,
                prompt_type=ptype,
                content=content,
                is_active=True,
            )
            db.add(prompt)
        
        updated.append(prompt_type_str)
    
    await db.commit()
    
    return {"message": "Prompts updated", "updated": updated}


# ============ Knowledge Base Linking ============

@router.post("/{bot_id}/knowledge-bases")
async def link_knowledge_bases(
    bot_id: str,
    request: KnowledgeBaseLinkRequest,
    db: AsyncSession = Depends(get_db),
):
    """Set the bot's knowledge base links to exactly the given list (add new, remove unchecked)."""
    result = await db.execute(
        select(Bot).where(Bot.id == bot_id)
    )
    bot = result.scalar_one_or_none()
    if not bot:
        raise HTTPException(status_code=404, detail="Bot not found")

    # Resolve requested IDs to valid KBs
    requested_ids = list(dict.fromkeys(request.knowledge_base_ids))  # preserve order, dedupe
    if not requested_ids:
        await db.execute(delete(bot_knowledge_bases).where(bot_knowledge_bases.c.bot_id == bot_id))
        await db.commit()
        return {"message": "Knowledge bases updated", "linked_ids": []}

    kb_result = await db.execute(
        select(KnowledgeBase).where(KnowledgeBase.id.in_(requested_ids))
    )
    valid_kbs = {str(kb.id): kb for kb in kb_result.scalars().all()}
    valid_ids = [kid for kid in requested_ids if kid in valid_kbs]

    # Replace all links: remove existing, then insert requested
    await db.execute(delete(bot_knowledge_bases).where(bot_knowledge_bases.c.bot_id == bot_id))
    for kb_id in valid_ids:
        await db.execute(
            insert(bot_knowledge_bases).values(bot_id=bot_id, knowledge_base_id=kb_id)
        )
    await db.commit()

    return {"message": "Knowledge bases updated", "linked_ids": valid_ids}


@router.delete("/{bot_id}/knowledge-bases/{kb_id}")
async def unlink_knowledge_base(
    bot_id: str,
    kb_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Unlink a knowledge base from a bot."""
    result = await db.execute(
        select(Bot).options(selectinload(Bot.knowledge_bases)).where(Bot.id == bot_id)
    )
    bot = result.scalar_one_or_none()
    
    if not bot:
        raise HTTPException(status_code=404, detail="Bot not found")
    
    # Find and remove KB
    for kb in bot.knowledge_bases:
        if str(kb.id) == kb_id:
            bot.knowledge_bases.remove(kb)
            await db.commit()
            return {"message": "Knowledge base unlinked", "kb_id": kb_id}
    
    raise HTTPException(status_code=404, detail="Knowledge base not linked to this bot")


# ============ Bot Testing ============

@router.post("/{bot_id}/test")
async def test_bot(
    bot_id: str,
    request: BotTestRequest,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Test a bot with a query (bot must belong to current admin)."""
    result = await db.execute(
        select(Bot).options(selectinload(Bot.knowledge_bases)).where(
            Bot.id == bot_id, Bot.admin_id == admin_id
        )
    )
    bot = result.scalar_one_or_none()
    if not bot:
        raise HTTPException(status_code=404, detail="Bot not found")
    
    # Bot.prompts is lazy="dynamic" so load prompts with a separate query
    prompts_result = await db.execute(select(BotPrompt).where(BotPrompt.bot_id == bot_id))
    prompts_list = list(prompts_result.scalars().all())
    
    # Get system and fallback prompts from bot's prompt panel
    system_prompt = None
    fallback_prompt = None
    for prompt in prompts_list:
        if prompt.prompt_type == PromptType.SYSTEM and prompt.is_active:
            system_prompt = prompt.content
        elif prompt.prompt_type == PromptType.FALLBACK and prompt.is_active:
            fallback_prompt = (prompt.content or "").strip()
    if not system_prompt:
        system_prompt = "You are a helpful assistant."
    if not fallback_prompt:
        from app.core.bot_prompts import DEFAULT_FALLBACK
        fallback_prompt = DEFAULT_FALLBACK
    
    # Get RAG context from linked knowledge bases
    from app.rag.retriever import semantic_search
    
    rag_context = ""
    sources = []
    
    # Search across all linked KBs
    kb_ids = [kb.id for kb in bot.knowledge_bases]
    if kb_ids:
        search_results = await semantic_search(
            query=request.query,
            db=db,
            top_k=5,
            knowledge_base_ids=kb_ids,
        )
        
        if search_results:
            rag_context = "\n\n".join([r["content"] for r in search_results])
            sources = [{"source_name": r["source_name"], "score": r["score"]} for r in search_results]
    
    # Strict knowledge-base instruction: answer only from provided context; use bot's fallback when no/insufficient context
    strict_instruction = (
        "Answer ONLY using the information provided in the context below. "
        "Do not invent, assume, or use external knowledge. "
        "If the answer is not in the context, say exactly: " + fallback_prompt.replace("\n", " ") + " "
        "Keep replies concise and natural, like a human agent."
    )
    
    # Generate response using OpenAI
    from app.config import settings
    
    if not settings.openai_api_key:
        return {
            "response": "OpenAI API key not configured",
            "sources": [],
        }
    
    from openai import AsyncOpenAI
    
    client = AsyncOpenAI(api_key=settings.openai_api_key)
    
    messages = [{"role": "system", "content": system_prompt}]
    
    if rag_context:
        messages.append({
            "role": "system",
            "content": f"{strict_instruction}\n\nContext:\n{rag_context}"
        })
    else:
        messages.append({
            "role": "system",
            "content": (
                strict_instruction
                + " No relevant context was found for this query. Say exactly: "
                + fallback_prompt.replace("\n", " ")
            )
        })
    
    messages.append({"role": "user", "content": request.query})
    
    try:
        response = await client.chat.completions.create(
            model=bot.model.value,
            messages=messages,
            temperature=min(bot.temperature, 0.5),  # Cap for stricter, less hallucinatory replies
            max_tokens=500,
        )
        
        return {
            "response": response.choices[0].message.content,
            "sources": sources,
            "model": bot.model.value,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error generating response: {str(e)}")


@router.post("/{bot_id}/retrain")
async def retrain_bot(
    bot_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Trigger bot retraining (apply approved fine-tune entries)."""
    result = await db.execute(
        select(Bot).where(Bot.id == bot_id)
    )
    bot = result.scalar_one_or_none()
    
    if not bot:
        raise HTTPException(status_code=404, detail="Bot not found")
    
    # Get approved fine-tune entries
    entries_result = await db.execute(
        select(FineTuneEntry).where(
            FineTuneEntry.bot_id == bot_id,
            FineTuneEntry.status == FineTuneStatus.APPROVED
        )
    )
    entries = entries_result.scalars().all()
    
    # Mark as applied
    for entry in entries:
        entry.status = FineTuneStatus.APPLIED
        entry.applied_at = datetime.utcnow()
    
    bot.last_trained_at = datetime.utcnow()
    await db.commit()
    
    return {
        "message": "Bot retrained",
        "entries_applied": len(entries),
        "last_trained_at": bot.last_trained_at.isoformat(),
    }
