"""Knowledge base management API routes."""

from datetime import datetime
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, BackgroundTasks
from pydantic import BaseModel, HttpUrl
from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_db
from app.models.knowledge import KnowledgeSource, KnowledgeChunk, SourceType, SourceStatus
from app.models.bot import KnowledgeBase
from app.config import settings
from app.api.deps import require_admin_id

router = APIRouter()


# ============ Request/Response Models ============

class WebCrawlCreate(BaseModel):
    """Request to crawl a web URL."""
    name: str
    url: str
    max_depth: int = 1  # 0 = single page only, 1 = page + direct links, etc.
    max_pages: int = 20  # Maximum number of pages to crawl
    tags: Optional[List[str]] = None


class ManualTextCreate(BaseModel):
    """Request to add manual text content."""
    name: str
    content: str
    tags: Optional[List[str]] = None


class ManualTextUpdate(BaseModel):
    """Request to update manual text content."""
    name: Optional[str] = None
    content: Optional[str] = None
    tags: Optional[List[str]] = None


class SourceResponse(BaseModel):
    """Knowledge source response."""
    id: str
    name: str
    type: str
    original_filename: Optional[str]
    file_size: Optional[int]
    url: Optional[str]
    content: Optional[str]
    status: str
    error_message: Optional[str]
    metadata: Optional[dict] = None  # Contains crawl settings, pages crawled, etc.
    tags: List[str]
    version: int
    chunk_count: int
    created_at: str
    updated_at: Optional[str]
    processed_at: Optional[str]


class ChunkResponse(BaseModel):
    """Knowledge chunk response."""
    id: str
    source_id: str
    content: str
    chunk_index: int
    metadata: dict


class SearchRequest(BaseModel):
    """Knowledge search request."""
    query: str
    top_k: int = 5
    tags: Optional[List[str]] = None


class SearchResult(BaseModel):
    """Knowledge search result."""
    chunk_id: str
    source_id: str
    source_name: str
    content: str
    score: float
    metadata: dict


class BulkActionRequest(BaseModel):
    """Bulk action request."""
    source_ids: List[str]
    action: str  # "delete", "resync"


# ============ File Upload Endpoint ============

@router.post("/sources/upload", response_model=SourceResponse)
async def upload_source(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    name: Optional[str] = Form(None),
    tags: Optional[str] = Form(None),  # Comma-separated
    db: AsyncSession = Depends(get_db),
):
    """
    Upload a document to the knowledge base.
    
    Supported formats: PDF, DOCX, TXT, Markdown, PPT, PPTX
    """
    # Determine file type
    filename = file.filename.lower()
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
    elif filename.endswith(".ppt"):
        source_type = SourceType.PPT
    else:
        raise HTTPException(
            status_code=400,
            detail="Unsupported file type. Supported: PDF, DOCX, TXT, Markdown, PPT, PPTX"
        )
    
    # Read file content
    content = await file.read()
    file_size = len(content)
    
    # Parse tags
    tag_list = []
    if tags:
        tag_list = [t.strip() for t in tags.split(",") if t.strip()]
    
    # Create source record
    source = KnowledgeSource(
        name=name or file.filename,
        type=source_type,
        original_filename=file.filename,
        file_size=file_size,
        status=SourceStatus.PENDING,
        tags=tag_list,
    )
    
    db.add(source)
    await db.commit()
    await db.refresh(source)
    
    # Process inline (for demo; in production use background tasks)
    try:
        from app.rag.ingestion import process_uploaded_file
        await process_uploaded_file(source, content, db)
    except Exception as e:
        source.status = SourceStatus.FAILED
        source.error_message = str(e)
        await db.commit()
    
    await db.refresh(source)
    return SourceResponse(**source.to_dict())


# Keep the old endpoint for backward compatibility
@router.post("/sources", response_model=SourceResponse)
async def upload_source_legacy(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    name: Optional[str] = Form(None),
    tags: Optional[str] = Form(None),
    db: AsyncSession = Depends(get_db),
):
    """Legacy upload endpoint - redirects to new endpoint."""
    return await upload_source(background_tasks, file, name, tags, db)


# ============ Web Crawl Endpoint ============

@router.post("/sources/crawl", response_model=SourceResponse)
async def add_web_source(
    request: WebCrawlCreate,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """
    Add a web URL to crawl and index.
    
    The crawler will:
    - Start from the given URL
    - Follow internal links up to max_depth levels
    - Crawl up to max_pages pages total
    - Only crawl pages from the same domain (no external links)
    
    To receive real-time progress updates, connect to WebSocket at:
    ws://host/ws/crawl-progress/{source_id}
    
    Args:
        name: Display name for this knowledge source
        url: Starting URL to crawl
        max_depth: How many levels of links to follow (0 = single page, 1 = page + direct links)
        max_pages: Maximum number of pages to crawl (default 20)
        tags: Optional tags for filtering
    """
    # Validate limits
    max_depth = min(max(request.max_depth, 0), 3)  # Limit to 0-3
    max_pages = min(max(request.max_pages, 1), 100)  # Limit to 1-100
    
    # Create source record with crawl settings in extra_data
    source = KnowledgeSource(
        name=request.name,
        type=SourceType.WEB_CRAWL,
        url=request.url,
        status=SourceStatus.PENDING,
        tags=request.tags or [],
        extra_data={
            "max_depth": max_depth,
            "max_pages": max_pages,
        },
    )
    
    db.add(source)
    await db.commit()
    await db.refresh(source)
    
    # Add background task to crawl with progress updates
    background_tasks.add_task(
        crawl_with_progress,
        source.id,
        max_depth,
        max_pages,
    )
    
    return SourceResponse(**source.to_dict())


async def crawl_with_progress(source_id: str, max_depth: int, max_pages: int):
    """Background task to crawl with WebSocket progress updates."""
    from app.db.database import AsyncSessionLocal
    from app.rag.ingestion import crawl_and_process_inline
    from app.api.websocket import crawl_progress_manager
    
    async def progress_callback(progress: dict):
        """Broadcast progress to connected WebSocket clients."""
        await crawl_progress_manager.broadcast_progress(source_id, progress)
    
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(KnowledgeSource).where(KnowledgeSource.id == source_id)
        )
        source = result.scalar_one_or_none()
        
        if not source:
            return
        
        try:
            await crawl_and_process_inline(
                source,
                db,
                max_depth=max_depth,
                max_pages=max_pages,
                progress_callback=progress_callback,
            )
            
            # Broadcast completion
            await progress_callback({
                "type": "completed",
                "status": "completed",
                "message": f"Successfully crawled and indexed {source.chunk_count} chunks",
            })
        except Exception as e:
            source.status = SourceStatus.FAILED
            source.error_message = str(e)
            await db.commit()
            
            # Broadcast error
            await progress_callback({
                "type": "error",
                "status": "failed",
                "message": str(e),
            })


# ============ Manual Text Entry Endpoint ============

@router.post("/sources/manual", response_model=SourceResponse)
async def add_manual_text(
    request: ManualTextCreate,
    db: AsyncSession = Depends(get_db),
):
    """
    Add manual text content (FAQs, documentation, etc.).
    
    Use this to add text that doesn't come from a file or URL.
    """
    # Create source record
    source = KnowledgeSource(
        name=request.name,
        type=SourceType.MANUAL,
        content=request.content,
        status=SourceStatus.PENDING,
        tags=request.tags or [],
    )
    
    db.add(source)
    await db.commit()
    await db.refresh(source)
    
    # Process the text
    try:
        from app.rag.ingestion import process_manual_text
        await process_manual_text(source, db)
    except Exception as e:
        source.status = SourceStatus.FAILED
        source.error_message = str(e)
        await db.commit()
    
    await db.refresh(source)
    return SourceResponse(**source.to_dict())


@router.put("/sources/{source_id}/manual", response_model=SourceResponse)
async def update_manual_text(
    source_id: str,
    request: ManualTextUpdate,
    db: AsyncSession = Depends(get_db),
):
    """
    Update a manual text source.
    
    This will re-process and re-index the content.
    """
    result = await db.execute(
        select(KnowledgeSource).where(KnowledgeSource.id == source_id)
    )
    source = result.scalar_one_or_none()
    
    if not source:
        raise HTTPException(status_code=404, detail="Source not found")
    
    if source.type != SourceType.MANUAL:
        raise HTTPException(status_code=400, detail="Can only update manual text sources with this endpoint")
    
    # Update fields
    if request.name is not None:
        source.name = request.name
    if request.content is not None:
        source.content = request.content
    if request.tags is not None:
        source.tags = request.tags
    
    # Delete existing chunks and re-process
    await db.execute(
        delete(KnowledgeChunk).where(KnowledgeChunk.source_id == source_id)
    )
    
    source.status = SourceStatus.PENDING
    source.error_message = None
    source.chunk_count = 0
    source.version += 1
    await db.commit()
    
    # Re-process the text
    try:
        from app.rag.ingestion import process_manual_text
        await process_manual_text(source, db)
    except Exception as e:
        source.status = SourceStatus.FAILED
        source.error_message = str(e)
        await db.commit()
    
    await db.refresh(source)
    return SourceResponse(**source.to_dict())


# ============ Source Management Endpoints ============

@router.get("/sources", response_model=List[SourceResponse])
async def list_sources(
    status: Optional[str] = None,
    type: Optional[str] = None,
    tag: Optional[str] = None,
    search: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
    db: AsyncSession = Depends(get_db),
):
    """List knowledge sources with optional filtering."""
    query = select(KnowledgeSource).order_by(KnowledgeSource.created_at.desc())
    
    if status:
        try:
            status_enum = SourceStatus(status)
            query = query.where(KnowledgeSource.status == status_enum)
        except ValueError:
            pass
    
    if type:
        try:
            type_enum = SourceType(type)
            query = query.where(KnowledgeSource.type == type_enum)
        except ValueError:
            pass
    
    # Search by name
    if search:
        query = query.where(KnowledgeSource.name.ilike(f"%{search}%"))
    
    query = query.limit(limit).offset(offset)
    result = await db.execute(query)
    sources = result.scalars().all()
    
    return [SourceResponse(**s.to_dict()) for s in sources]


@router.get("/sources/{source_id}", response_model=SourceResponse)
async def get_source(source_id: str, db: AsyncSession = Depends(get_db)):
    """Get a specific knowledge source."""
    result = await db.execute(
        select(KnowledgeSource).where(KnowledgeSource.id == source_id)
    )
    source = result.scalar_one_or_none()
    
    if not source:
        raise HTTPException(status_code=404, detail="Source not found")
    
    return SourceResponse(**source.to_dict())


@router.delete("/sources/{source_id}")
async def delete_source(source_id: str, db: AsyncSession = Depends(get_db)):
    """Delete a knowledge source and its chunks."""
    result = await db.execute(
        select(KnowledgeSource).where(KnowledgeSource.id == source_id)
    )
    source = result.scalar_one_or_none()
    
    if not source:
        raise HTTPException(status_code=404, detail="Source not found")
    
    # Delete chunks first
    await db.execute(
        delete(KnowledgeChunk).where(KnowledgeChunk.source_id == source_id)
    )
    
    # Delete source
    await db.delete(source)
    await db.commit()
    
    return {"message": "Source deleted successfully"}


@router.post("/sources/{source_id}/sync", response_model=SourceResponse)
async def sync_source(
    source_id: str,
    db: AsyncSession = Depends(get_db),
):
    """
    Re-sync a knowledge source.
    
    For web crawl sources, this will re-fetch the URL.
    For manual text sources, this will re-process the content.
    For file-based sources, you'll need to re-upload the file.
    """
    result = await db.execute(
        select(KnowledgeSource).where(KnowledgeSource.id == source_id)
    )
    source = result.scalar_one_or_none()
    
    if not source:
        raise HTTPException(status_code=404, detail="Source not found")
    
    # Delete existing chunks
    await db.execute(
        delete(KnowledgeChunk).where(KnowledgeChunk.source_id == source_id)
    )
    
    # Update status
    source.status = SourceStatus.PENDING
    source.error_message = None
    source.chunk_count = 0
    source.version += 1
    await db.commit()
    
    # Re-process based on type
    try:
        from app.rag.ingestion import crawl_and_process_inline, process_manual_text, process_faq_source
        
        if source.type == SourceType.WEB_CRAWL:
            await crawl_and_process_inline(source, db)
        elif source.type == SourceType.MANUAL:
            await process_manual_text(source, db)
        elif source.type == SourceType.FAQ:
            await process_faq_source(source, db)
        else:
            # File-based sources need re-upload
            source.status = SourceStatus.FAILED
            source.error_message = "File-based sources require re-upload to sync. Please delete and re-upload the file."
            await db.commit()
    except Exception as e:
        source.status = SourceStatus.FAILED
        source.error_message = str(e)
        await db.commit()
    
    await db.refresh(source)
    return SourceResponse(**source.to_dict())


# Legacy reindex endpoint
@router.post("/sources/{source_id}/reindex")
async def reindex_source(
    source_id: str,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """Re-process and re-index a knowledge source. (Legacy - use /sync instead)"""
    return await sync_source(source_id, db)


# ============ Bulk Operations ============

@router.post("/sources/bulk")
async def bulk_action(
    request: BulkActionRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Perform bulk operations on multiple sources.
    
    Actions:
    - delete: Delete all specified sources
    - resync: Re-sync all specified sources
    """
    results = {"success": [], "failed": []}
    
    for source_id in request.source_ids:
        try:
            if request.action == "delete":
                # Delete chunks
                await db.execute(
                    delete(KnowledgeChunk).where(KnowledgeChunk.source_id == source_id)
                )
                # Delete source
                result = await db.execute(
                    select(KnowledgeSource).where(KnowledgeSource.id == source_id)
                )
                source = result.scalar_one_or_none()
                if source:
                    await db.delete(source)
                    results["success"].append(source_id)
                else:
                    results["failed"].append({"id": source_id, "error": "Not found"})
                    
            elif request.action == "resync":
                result = await db.execute(
                    select(KnowledgeSource).where(KnowledgeSource.id == source_id)
                )
                source = result.scalar_one_or_none()
                if source:
                    # For web crawl and manual, we can resync
                    if source.type in (SourceType.WEB_CRAWL, SourceType.MANUAL, SourceType.FAQ):
                        await db.execute(
                            delete(KnowledgeChunk).where(KnowledgeChunk.source_id == source_id)
                        )
                        source.status = SourceStatus.PENDING
                        source.version += 1
                        await db.commit()
                        
                        from app.rag.ingestion import crawl_and_process_inline, process_manual_text
                        if source.type == SourceType.WEB_CRAWL:
                            await crawl_and_process_inline(source, db)
                        else:
                            await process_manual_text(source, db)
                        results["success"].append(source_id)
                    else:
                        results["failed"].append({"id": source_id, "error": "File-based sources require re-upload"})
                else:
                    results["failed"].append({"id": source_id, "error": "Not found"})
            else:
                results["failed"].append({"id": source_id, "error": f"Unknown action: {request.action}"})
                
        except Exception as e:
            results["failed"].append({"id": source_id, "error": str(e)})
    
    await db.commit()
    return results


# ============ Chunk Endpoints ============

@router.get("/sources/{source_id}/chunks", response_model=List[ChunkResponse])
async def get_source_chunks(
    source_id: str,
    limit: int = 100,
    offset: int = 0,
    admin_id: str = Depends(require_admin_id),
    db: AsyncSession = Depends(get_db),
):
    """Get chunks for a source (source must belong to a KB owned by current admin)."""
    # Ensure source belongs to a knowledge base owned by this admin
    source_result = await db.execute(
        select(KnowledgeSource).join(
            KnowledgeBase,
            KnowledgeSource.knowledge_base_id == KnowledgeBase.id,
        ).where(
            KnowledgeSource.id == source_id,
            KnowledgeBase.admin_id == admin_id,
        )
    )
    if not source_result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Source not found")
    result = await db.execute(
        select(KnowledgeChunk)
        .where(KnowledgeChunk.source_id == source_id)
        .order_by(KnowledgeChunk.chunk_index)
        .limit(limit)
        .offset(offset)
    )
    chunks = result.scalars().all()
    return [
        ChunkResponse(
            id=str(c.id),
            source_id=str(c.source_id),
            content=c.content,
            chunk_index=c.chunk_index,
            metadata=c.extra_data or {},
        )
        for c in chunks
    ]


# ============ Search Endpoint ============

@router.post("/search", response_model=List[SearchResult])
async def search_knowledge(
    request: SearchRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Search the knowledge base using hybrid search (vector + keyword).
    """
    from app.rag.retriever import hybrid_search
    
    results = await hybrid_search(
        query=request.query,
        top_k=request.top_k,
        tags=request.tags,
        db=db,
    )
    
    return results


# ============ Statistics Endpoint ============

@router.get("/stats")
async def get_knowledge_stats(db: AsyncSession = Depends(get_db)):
    """Get knowledge base statistics."""
    from sqlalchemy import func
    
    # Total sources
    sources_result = await db.execute(select(func.count(KnowledgeSource.id)))
    total_sources = sources_result.scalar()
    
    # Total chunks
    chunks_result = await db.execute(select(func.count(KnowledgeChunk.id)))
    total_chunks = chunks_result.scalar()
    
    # Sources by status
    status_query = select(
        KnowledgeSource.status, func.count(KnowledgeSource.id)
    ).group_by(KnowledgeSource.status)
    status_result = await db.execute(status_query)
    by_status = {str(row[0].value): row[1] for row in status_result.all() if row[0]}
    
    # Sources by type
    type_query = select(
        KnowledgeSource.type, func.count(KnowledgeSource.id)
    ).group_by(KnowledgeSource.type)
    type_result = await db.execute(type_query)
    by_type = {str(row[0].value): row[1] for row in type_result.all() if row[0]}
    
    # Recent activity
    recent_query = select(KnowledgeSource).order_by(
        KnowledgeSource.updated_at.desc()
    ).limit(5)
    recent_result = await db.execute(recent_query)
    recent_sources = recent_result.scalars().all()
    
    return {
        "total_sources": total_sources,
        "total_chunks": total_chunks,
        "by_status": by_status,
        "by_type": by_type,
        "recent_sources": [s.to_dict() for s in recent_sources],
    }


# ============ Source Types Info ============

@router.get("/types")
async def get_source_types():
    """Get information about supported source types."""
    return {
        "file_types": [
            {"type": "pdf", "label": "PDF Document", "extensions": [".pdf"]},
            {"type": "docx", "label": "Word Document", "extensions": [".docx"]},
            {"type": "txt", "label": "Plain Text", "extensions": [".txt"]},
            {"type": "markdown", "label": "Markdown", "extensions": [".md", ".markdown"]},
            {"type": "pptx", "label": "PowerPoint", "extensions": [".pptx"]},
            {"type": "ppt", "label": "PowerPoint (Legacy)", "extensions": [".ppt"]},
        ],
        "other_types": [
            {"type": "web_crawl", "label": "Web URL", "description": "Crawl and index a webpage"},
            {"type": "manual", "label": "Manual Text", "description": "Enter text content manually (FAQs, documentation)"},
        ],
        "all_extensions": [".pdf", ".docx", ".txt", ".md", ".markdown", ".pptx", ".ppt"],
    }
