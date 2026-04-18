"""Knowledge Base management API routes."""

from datetime import datetime
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, BackgroundTasks
from pydantic import BaseModel
from sqlalchemy import select, func, delete as sql_delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_db
from app.models.bot import KnowledgeBase, bot_knowledge_bases
from app.models.knowledge import KnowledgeSource, KnowledgeChunk, SourceType, SourceStatus
from app.api.deps import require_admin_id

router = APIRouter()


# ============ Request/Response Models ============

class KnowledgeBaseCreate(BaseModel):
    """Request to create a knowledge base."""
    name: str
    description: Optional[str] = None


class KnowledgeBaseUpdate(BaseModel):
    """Request to update a knowledge base."""
    name: Optional[str] = None
    description: Optional[str] = None


class KnowledgeBaseResponse(BaseModel):
    """Knowledge base response."""
    id: str
    name: str
    description: Optional[str]
    source_count: int
    total_chunks: int
    created_at: Optional[str] = None
    updated_at: Optional[str] = None


class KnowledgeBaseListResponse(BaseModel):
    """List of knowledge bases response."""
    items: List[KnowledgeBaseResponse]
    total: int


# ============ Endpoints ============

@router.get("/bases", response_model=KnowledgeBaseListResponse)
async def list_knowledge_bases(
    skip: int = 0,
    limit: int = 50,
    search: Optional[str] = None,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """List knowledge bases for current admin."""
    query = select(KnowledgeBase).where(KnowledgeBase.admin_id == admin_id).order_by(KnowledgeBase.created_at.desc())

    if search:
        query = query.where(KnowledgeBase.name.ilike(f"%{search}%"))

    # Get total count (scoped)
    count_query = select(func.count(KnowledgeBase.id)).where(KnowledgeBase.admin_id == admin_id)
    if search:
        count_query = count_query.where(KnowledgeBase.name.ilike(f"%{search}%"))
    total_result = await db.execute(count_query)
    total = total_result.scalar() or 0
    
    # Get paginated results
    query = query.offset(skip).limit(limit)
    result = await db.execute(query)
    kbs = result.scalars().all()
    
    # Compute stats for each KB
    items = []
    for kb in kbs:
        # Get source count
        source_count_result = await db.execute(
            select(func.count(KnowledgeSource.id)).where(
                KnowledgeSource.knowledge_base_id == kb.id
            )
        )
        source_count = source_count_result.scalar() or 0
        
        # Get total chunks
        chunk_count_result = await db.execute(
            select(func.count(KnowledgeChunk.id)).where(
                KnowledgeChunk.source_id.in_(
                    select(KnowledgeSource.id).where(
                        KnowledgeSource.knowledge_base_id == kb.id
                    )
                )
            )
        )
        total_chunks = chunk_count_result.scalar() or 0
        
        items.append(KnowledgeBaseResponse(
            id=str(kb.id),
            name=kb.name,
            description=kb.description,
            source_count=source_count,
            total_chunks=total_chunks,
            created_at=kb.created_at.isoformat() if kb.created_at else None,
            updated_at=kb.updated_at.isoformat() if kb.updated_at else None,
        ))
    
    return KnowledgeBaseListResponse(items=items, total=total)


@router.post("/bases", response_model=KnowledgeBaseResponse)
async def create_knowledge_base(
    request: KnowledgeBaseCreate,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Create a new knowledge base for current admin. Names must be unique (case-insensitive) per admin."""
    name_trimmed = (request.name or "").strip()
    if not name_trimmed:
        raise HTTPException(status_code=400, detail="Name is required")
    # Case-insensitive duplicate check within this admin
    all_kb_result = await db.execute(
        select(KnowledgeBase).where(KnowledgeBase.admin_id == admin_id, KnowledgeBase.name.isnot(None))
    )
    for kb_row in all_kb_result.scalars().all():
        if kb_row.name and kb_row.name.strip().lower() == name_trimmed.lower():
            raise HTTPException(
                status_code=400,
                detail="A knowledge base with this name already exists. Please use a different name.",
            )
    kb = KnowledgeBase(
        admin_id=admin_id,
        name=name_trimmed,
        description=request.description,
    )
    
    db.add(kb)
    await db.commit()
    await db.refresh(kb)
    
    return KnowledgeBaseResponse(
        id=str(kb.id),
        name=kb.name,
        description=kb.description,
        source_count=0,
        total_chunks=0,
        created_at=kb.created_at.isoformat() if kb.created_at else None,
        updated_at=kb.updated_at.isoformat() if kb.updated_at else None,
    )


@router.get("/bases/{kb_id}", response_model=KnowledgeBaseResponse)
async def get_knowledge_base(
    kb_id: str,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Get a specific knowledge base (must belong to current admin)."""
    result = await db.execute(
        select(KnowledgeBase).where(KnowledgeBase.id == kb_id, KnowledgeBase.admin_id == admin_id)
    )
    kb = result.scalar_one_or_none()

    if not kb:
        raise HTTPException(status_code=404, detail="Knowledge base not found")
    
    # Get source count
    source_count_result = await db.execute(
        select(func.count(KnowledgeSource.id)).where(
            KnowledgeSource.knowledge_base_id == kb.id
        )
    )
    source_count = source_count_result.scalar() or 0
    
    # Get total chunks
    chunk_count_result = await db.execute(
        select(func.count(KnowledgeChunk.id)).where(
            KnowledgeChunk.source_id.in_(
                select(KnowledgeSource.id).where(
                    KnowledgeSource.knowledge_base_id == kb.id
                )
            )
        )
    )
    total_chunks = chunk_count_result.scalar() or 0
    
    return KnowledgeBaseResponse(
        id=str(kb.id),
        name=kb.name,
        description=kb.description,
        source_count=source_count,
        total_chunks=total_chunks,
        created_at=kb.created_at.isoformat() if kb.created_at else None,
        updated_at=kb.updated_at.isoformat() if kb.updated_at else None,
    )


@router.put("/bases/{kb_id}", response_model=KnowledgeBaseResponse)
async def update_knowledge_base(
    kb_id: str,
    request: KnowledgeBaseUpdate,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Update a knowledge base (must belong to current admin)."""
    result = await db.execute(
        select(KnowledgeBase).where(KnowledgeBase.id == kb_id, KnowledgeBase.admin_id == admin_id)
    )
    kb = result.scalar_one_or_none()

    if not kb:
        raise HTTPException(status_code=404, detail="Knowledge base not found")
    
    if request.name is not None:
        name_trimmed = (request.name or "").strip()
        if not name_trimmed:
            raise HTTPException(status_code=400, detail="Name cannot be empty")
        all_kb_result = await db.execute(
            select(KnowledgeBase).where(KnowledgeBase.id != kb_id, KnowledgeBase.name.isnot(None))
        )
        for kb_row in all_kb_result.scalars().all():
            if kb_row.name and kb_row.name.strip().lower() == name_trimmed.lower():
                raise HTTPException(
                    status_code=400,
                    detail="A knowledge base with this name already exists. Please use a different name.",
                )
        kb.name = name_trimmed
    if request.description is not None:
        kb.description = request.description
    
    kb.updated_at = datetime.utcnow()
    await db.commit()
    await db.refresh(kb)
    
    # Get counts
    source_count_result = await db.execute(
        select(func.count(KnowledgeSource.id)).where(
            KnowledgeSource.knowledge_base_id == kb.id
        )
    )
    source_count = source_count_result.scalar() or 0
    
    chunk_count_result = await db.execute(
        select(func.count(KnowledgeChunk.id)).where(
            KnowledgeChunk.source_id.in_(
                select(KnowledgeSource.id).where(
                    KnowledgeSource.knowledge_base_id == kb.id
                )
            )
        )
    )
    total_chunks = chunk_count_result.scalar() or 0
    
    return KnowledgeBaseResponse(
        id=str(kb.id),
        name=kb.name,
        description=kb.description,
        source_count=source_count,
        total_chunks=total_chunks,
        created_at=kb.created_at.isoformat() if kb.created_at else None,
        updated_at=kb.updated_at.isoformat() if kb.updated_at else None,
    )


@router.delete("/bases/{kb_id}")
async def delete_knowledge_base(
    kb_id: str,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Delete a knowledge base and all its sources (must belong to current admin). Unlinks from all bots first."""
    result = await db.execute(
        select(KnowledgeBase).where(KnowledgeBase.id == kb_id, KnowledgeBase.admin_id == admin_id)
    )
    kb = result.scalar_one_or_none()

    if not kb:
        raise HTTPException(status_code=404, detail="Knowledge base not found")
    
    # Unlink this KB from all bots (required before deleting KB due to FK)
    await db.execute(
        sql_delete(bot_knowledge_bases).where(
            bot_knowledge_bases.c.knowledge_base_id == kb_id
        )
    )
    
    # Delete all chunks for sources in this KB
    source_ids_query = select(KnowledgeSource.id).where(
        KnowledgeSource.knowledge_base_id == kb_id
    )
    source_ids_result = await db.execute(source_ids_query)
    source_ids = [row[0] for row in source_ids_result.fetchall()]
    
    if source_ids:
        await db.execute(
            sql_delete(KnowledgeChunk).where(KnowledgeChunk.source_id.in_(source_ids))
        )
    await db.execute(
        sql_delete(KnowledgeSource).where(KnowledgeSource.knowledge_base_id == kb_id)
    )
    
    # Delete the KB
    await db.delete(kb)
    await db.commit()
    
    return {"message": "Knowledge base deleted", "id": kb_id}


@router.get("/bases/{kb_id}/sources")
async def list_knowledge_base_sources(
    kb_id: str,
    skip: int = 0,
    limit: int = 50,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """List all sources in a knowledge base (must belong to current admin)."""
    # Check KB exists and belongs to admin
    result = await db.execute(
        select(KnowledgeBase).where(KnowledgeBase.id == kb_id, KnowledgeBase.admin_id == admin_id)
    )
    kb = result.scalar_one_or_none()
    
    if not kb:
        raise HTTPException(status_code=404, detail="Knowledge base not found")
    
    # Get sources
    query = select(KnowledgeSource).where(
        KnowledgeSource.knowledge_base_id == kb_id
    ).order_by(KnowledgeSource.created_at.desc()).offset(skip).limit(limit)
    
    result = await db.execute(query)
    sources = result.scalars().all()
    
    # Get total count
    count_result = await db.execute(
        select(func.count(KnowledgeSource.id)).where(
            KnowledgeSource.knowledge_base_id == kb_id
        )
    )
    total = count_result.scalar() or 0
    
    return {
        "items": [s.to_dict() for s in sources],
        "total": total,
        "knowledge_base": kb.to_dict(),
    }


# ============ Source creation (sources only under a KB) ============

class WebCrawlCreate(BaseModel):
    """Request to add a web crawl source to a knowledge base."""
    name: str
    url: str
    max_depth: int = 1
    max_pages: int = 20
    tags: Optional[List[str]] = None


class ManualTextCreate(BaseModel):
    """Request to add manual text to a knowledge base."""
    name: str
    content: str
    tags: Optional[List[str]] = None


class FAQEntry(BaseModel):
    """Single FAQ Q&A pair."""
    question: str
    answer: str


class FAQCreate(BaseModel):
    """Request to add FAQ source to a knowledge base."""
    name: str
    entries: List[FAQEntry]


class FAQUpdate(BaseModel):
    """Request to update FAQ source."""
    name: Optional[str] = None
    entries: Optional[List[FAQEntry]] = None


class ManualTextUpdate(BaseModel):
    """Request to update manual text source."""
    name: Optional[str] = None
    content: Optional[str] = None
    tags: Optional[List[str]] = None


class WebCrawlUpdate(BaseModel):
    """Request to update web crawl source."""
    name: Optional[str] = None
    url: Optional[str] = None
    max_depth: Optional[int] = None
    max_pages: Optional[int] = None


class SourceNameUpdate(BaseModel):
    """Request to update source name (e.g. for documents)."""
    name: str


async def _ensure_kb_exists(kb_id: str, db: AsyncSession, admin_id: Optional[str] = None):
    """Raise 404 if KB does not exist (optionally scoped to admin_id)."""
    query = select(KnowledgeBase).where(KnowledgeBase.id == kb_id)
    if admin_id is not None:
        query = query.where(KnowledgeBase.admin_id == admin_id)
    result = await db.execute(query)
    kb = result.scalar_one_or_none()
    if not kb:
        raise HTTPException(status_code=404, detail="Knowledge base not found")
    return kb


@router.post("/bases/{kb_id}/sources/upload")
async def upload_source_to_kb(
    kb_id: str,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    name: Optional[str] = Form(None),
    tags: Optional[str] = Form(None),
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Upload a document to a knowledge base. Sources exist only under a KB."""
    await _ensure_kb_exists(kb_id, db, admin_id)

    filename = (file.filename or "").lower()
    if filename.endswith(".pdf"):
        source_type = SourceType.PDF
    elif filename.endswith(".docx"):
        source_type = SourceType.DOCX
    elif filename.endswith(".txt"):
        source_type = SourceType.TXT
    elif filename.endswith(".md") or filename.endswith(".markdown"):
        source_type = SourceType.MARKDOWN
    elif filename.endswith(".pptx"):
        source_type = SourceType.PPTX
    else:
        raise HTTPException(status_code=400, detail="Unsupported file type. Use PDF, DOCX, TXT, Markdown or PPTX")

    content = await file.read()
    tag_list = [t.strip() for t in (tags or "").split(",") if t.strip()]

    source = KnowledgeSource(
        knowledge_base_id=kb_id,
        name=name or file.filename or "Upload",
        type=source_type,
        original_filename=file.filename,
        file_size=len(content),
        status=SourceStatus.PENDING,
        tags=tag_list,
    )
    db.add(source)
    await db.commit()
    await db.refresh(source)

    try:
        from app.rag.ingestion import process_uploaded_file
        await process_uploaded_file(source, content, db)
    except Exception as e:
        source.status = SourceStatus.FAILED
        source.error_message = str(e)
        await db.commit()
    await db.refresh(source)
    return source.to_dict()


@router.post("/bases/{kb_id}/sources/crawl")
async def add_crawl_source_to_kb(
    kb_id: str,
    request: WebCrawlCreate,
    background_tasks: BackgroundTasks,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Add a web crawl source to a knowledge base."""
    await _ensure_kb_exists(kb_id, db, admin_id)

    max_depth = min(max(request.max_depth, 0), 3)
    max_pages = min(max(request.max_pages, 1), 100)

    source = KnowledgeSource(
        knowledge_base_id=kb_id,
        name=request.name,
        type=SourceType.WEB_CRAWL,
        url=request.url,
        status=SourceStatus.PENDING,
        tags=request.tags or [],
        extra_data={"max_depth": max_depth, "max_pages": max_pages},
    )
    db.add(source)
    await db.commit()
    await db.refresh(source)

    async def crawl_task():
        from app.db.database import AsyncSessionLocal
        from app.rag.ingestion import crawl_and_process_inline
        async with AsyncSessionLocal() as sess:
            r = await sess.execute(select(KnowledgeSource).where(KnowledgeSource.id == source.id))
            s = r.scalar_one_or_none()
            if s:
                await crawl_and_process_inline(s, sess, max_depth=max_depth, max_pages=max_pages)

    background_tasks.add_task(crawl_task)
    return source.to_dict()


@router.post("/bases/{kb_id}/sources/manual")
async def add_manual_source_to_kb(
    kb_id: str,
    request: ManualTextCreate,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Add manual text source to a knowledge base."""
    await _ensure_kb_exists(kb_id, db, admin_id)
    
    source = KnowledgeSource(
        knowledge_base_id=kb_id,
        name=request.name,
        type=SourceType.MANUAL,
        content=request.content,
        status=SourceStatus.PENDING,
        tags=request.tags or [],
    )
    db.add(source)
    await db.commit()
    await db.refresh(source)

    try:
        from app.rag.ingestion import process_manual_text
        await process_manual_text(source, db)
    except Exception as e:
        source.status = SourceStatus.FAILED
        source.error_message = str(e)
        await db.commit()
    await db.refresh(source)
    return source.to_dict()


@router.post("/bases/{kb_id}/sources/faq")
async def add_faq_source_to_kb(
    kb_id: str,
    request: FAQCreate,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Add FAQ source (Q&A pairs) to a knowledge base."""
    await _ensure_kb_exists(kb_id, db, admin_id)

    entries = [{"question": e.question.strip(), "answer": e.answer.strip()} for e in request.entries if e.question.strip() or e.answer.strip()]
    if not entries:
        raise HTTPException(status_code=400, detail="At least one question and answer pair is required")

    source = KnowledgeSource(
        knowledge_base_id=kb_id,
        name=request.name,
        type=SourceType.FAQ,
        content=None,
        status=SourceStatus.PENDING,
        tags=[],
        extra_data={"faq_entries": entries},
    )
    db.add(source)
    await db.commit()
    await db.refresh(source)

    try:
        from app.rag.ingestion import process_faq_source
        await process_faq_source(source, db)
    except Exception as e:
        source.status = SourceStatus.FAILED
        source.error_message = str(e)
        await db.commit()
    await db.refresh(source)
    return source.to_dict()


async def _get_kb_source(kb_id: str, source_id: str, db: AsyncSession, admin_id: Optional[str] = None):
    """Get a source by kb_id and source_id or raise 404 (optionally scoped to admin)."""
    await _ensure_kb_exists(kb_id, db, admin_id)
    result = await db.execute(
        select(KnowledgeSource).where(
            KnowledgeSource.id == source_id,
            KnowledgeSource.knowledge_base_id == kb_id,
        )
    )
    source = result.scalar_one_or_none()
    if not source:
        raise HTTPException(status_code=404, detail="Source not found")
    return source


@router.get("/bases/{kb_id}/sources/{source_id}")
async def get_kb_source(
    kb_id: str,
    source_id: str,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Get a single source (full detail including metadata for edit)."""
    source = await _get_kb_source(kb_id, source_id, db, admin_id)
    return source.to_dict()


@router.delete("/bases/{kb_id}/sources/{source_id}")
async def delete_kb_source(
    kb_id: str,
    source_id: str,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Delete a source from a knowledge base."""
    source = await _get_kb_source(kb_id, source_id, db, admin_id)
    await db.execute(sql_delete(KnowledgeChunk).where(KnowledgeChunk.source_id == source_id))
    await db.delete(source)
    await db.commit()
    return {"message": "Source deleted", "id": source_id}


@router.put("/bases/{kb_id}/sources/{source_id}/faq")
async def update_faq_source(
    kb_id: str,
    source_id: str,
    request: FAQUpdate,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Update FAQ source (name and/or entries). Re-ingests as chunks after save."""
    source = await _get_kb_source(kb_id, source_id, db, admin_id)
    if source.type != SourceType.FAQ:
        raise HTTPException(status_code=400, detail="Source is not an FAQ source")
    if request.name is not None:
        source.name = request.name
    if request.entries is not None:
        entries = [{"question": e.question.strip(), "answer": e.answer.strip()} for e in request.entries if e.question.strip() or e.answer.strip()]
        if not entries:
            raise HTTPException(status_code=400, detail="At least one question and answer pair is required")
        source.extra_data = (source.extra_data or {}) | {"faq_entries": entries}
    await db.commit()
    await db.refresh(source)
    await db.execute(sql_delete(KnowledgeChunk).where(KnowledgeChunk.source_id == source_id))
    source.status = SourceStatus.PENDING
    source.chunk_count = 0
    source.version = (source.version or 0) + 1
    await db.commit()
    try:
        from app.rag.ingestion import process_faq_source
        await process_faq_source(source, db)
    except Exception as e:
        source.status = SourceStatus.FAILED
        source.error_message = str(e)
        await db.commit()
    await db.refresh(source)
    return source.to_dict()


@router.put("/bases/{kb_id}/sources/{source_id}/manual")
async def update_manual_source(
    kb_id: str,
    source_id: str,
    request: ManualTextUpdate,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Update manual text source. Re-ingests as chunks after save."""
    source = await _get_kb_source(kb_id, source_id, db, admin_id)
    if source.type != SourceType.MANUAL:
        raise HTTPException(status_code=400, detail="Source is not a manual text source")
    if request.name is not None:
        source.name = request.name
    if request.content is not None:
        source.content = request.content
    if request.tags is not None:
        source.tags = request.tags
    await db.commit()
    await db.refresh(source)
    await db.execute(sql_delete(KnowledgeChunk).where(KnowledgeChunk.source_id == source_id))
    source.status = SourceStatus.PENDING
    source.chunk_count = 0
    source.version = (source.version or 0) + 1
    await db.commit()
    try:
        from app.rag.ingestion import process_manual_text
        await process_manual_text(source, db)
    except Exception as e:
        source.status = SourceStatus.FAILED
        source.error_message = str(e)
        await db.commit()
    await db.refresh(source)
    return source.to_dict()


@router.put("/bases/{kb_id}/sources/{source_id}/crawl")
async def update_crawl_source(
    kb_id: str,
    source_id: str,
    request: WebCrawlUpdate,
    background_tasks: BackgroundTasks,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Update web crawl source (name, URL, settings). Does not re-crawl; use sync to re-crawl."""
    source = await _get_kb_source(kb_id, source_id, db, admin_id)
    if source.type != SourceType.WEB_CRAWL:
        raise HTTPException(status_code=400, detail="Source is not a web crawl source")
    if request.name is not None:
        source.name = request.name
    if request.url is not None:
        source.url = request.url
    extra = source.extra_data or {}
    if request.max_depth is not None:
        extra["max_depth"] = min(max(request.max_depth, 0), 3)
    if request.max_pages is not None:
        extra["max_pages"] = min(max(request.max_pages, 1), 100)
    source.extra_data = extra
    await db.commit()
    await db.refresh(source)
    return source.to_dict()


@router.patch("/bases/{kb_id}/sources/{source_id}")
async def update_source_name(
    kb_id: str,
    source_id: str,
    request: SourceNameUpdate,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Update source name (for any type, e.g. documents)."""
    source = await _get_kb_source(kb_id, source_id, db, admin_id)
    source.name = request.name
    await db.commit()
    await db.refresh(source)
    return source.to_dict()


@router.post("/bases/{kb_id}/sources/{source_id}/sync")
async def sync_kb_source(
    kb_id: str,
    source_id: str,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Re-sync a source (re-process and re-ingest into vector DB)."""
    source = await _get_kb_source(kb_id, source_id, db, admin_id)

    await db.execute(sql_delete(KnowledgeChunk).where(KnowledgeChunk.source_id == source_id))
    source.status = SourceStatus.PENDING
    source.error_message = None
    source.chunk_count = 0
    source.version = (source.version or 0) + 1
    await db.commit()

    try:
        from app.rag.ingestion import process_manual_text, process_faq_source, crawl_and_process_inline
        if source.type == SourceType.WEB_CRAWL:
            await crawl_and_process_inline(source, db, max_depth=source.extra_data.get("max_depth", 1), max_pages=source.extra_data.get("max_pages", 20))
        elif source.type == SourceType.MANUAL:
            await process_manual_text(source, db)
        elif source.type == SourceType.FAQ:
            await process_faq_source(source, db)
        else:
            source.status = SourceStatus.FAILED
            source.error_message = "File-based sources require re-upload to sync."
            await db.commit()
    except Exception as e:
        source.status = SourceStatus.FAILED
        source.error_message = str(e)
        await db.commit()
    await db.refresh(source)
    return source.to_dict()
