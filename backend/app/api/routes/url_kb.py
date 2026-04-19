"""URL KB routes (Mongo-backed, no OpenAI required)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, HttpUrl
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.db.database import get_db

router = APIRouter()


class UrlKBSyncRequest(BaseModel):
    source: str = "cblu"
    start_url: HttpUrl
    max_depth: int = 2
    max_pages: int = 60


class UrlKBSearchRequest(BaseModel):
    query: str
    source: Optional[str] = "cblu"
    top_k: int = 5


@router.post("/sync")
async def sync_url_kb(
    request: UrlKBSyncRequest,
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """
    Crawl a website and store its text in MongoDB for keyword search.

    This path does NOT use embeddings and does NOT require OpenAI.
    """
    # Validate limits
    max_depth = min(max(int(request.max_depth), 0), 3)
    max_pages = min(max(int(request.max_pages), 1), 300)

    try:
        from app.rag.chunker import DocumentChunker
        from app.rag.url_kb import upsert_crawled_chunks, crawl_site_urlkb

        pages = await crawl_site_urlkb(str(request.start_url), max_depth=max_depth, max_pages=max_pages)
        if not pages:
            raise HTTPException(status_code=400, detail="No pages crawled from the URL")

        chunker = DocumentChunker()
        stored = await upsert_crawled_chunks(
            db,
            source=request.source,
            pages=pages,
            chunker=chunker,
        )

        return {
            "source": request.source,
            "start_url": str(request.start_url),
            "pages_crawled": len(pages),
            **stored,
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)[:300])


@router.post("/search")
async def search_url_kb(
    request: UrlKBSearchRequest,
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """Keyword search over crawled URL KB chunks."""
    q = (request.query or "").strip()
    if not q:
        raise HTTPException(status_code=400, detail="query is required")

    from app.rag.url_kb import search_url_kb as _search

    results = await _search(
        db,
        query=q,
        source=request.source,
        top_k=min(max(int(request.top_k), 1), 15),
    )
    return {"items": results, "count": len(results)}

