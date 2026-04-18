"""Document ingestion pipeline for RAG."""

import io
import json
from datetime import datetime
from typing import Optional, List, Set
from urllib.parse import urlparse, urljoin

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from pptx import Presentation
from app.models.knowledge import KnowledgeSource, KnowledgeChunk, SourceStatus, SourceType
from app.rag.chunker import DocumentChunker
from app.rag.embedder import Embedder
from app.config import settings


async def process_source(source_id: str, db: AsyncSession):
    """
    Process a knowledge source (background task).
    """
    result = await db.execute(
        select(KnowledgeSource).where(KnowledgeSource.id == source_id)
    )
    source = result.scalar_one_or_none()
    
    if not source:
        return
    
    try:
        source.status = SourceStatus.PROCESSING
        await db.commit()
        
        if source.type == SourceType.WEB_CRAWL:
            await crawl_and_process_inline(source, db)
        elif source.type == SourceType.MANUAL:
            await process_manual_text(source, db)
        elif source.type == SourceType.FAQ:
            await process_faq_source(source, db)
        else:
            source.status = SourceStatus.COMPLETED
            source.processed_at = datetime.utcnow()
            await db.commit()
        
    except Exception as e:
        source.status = SourceStatus.FAILED
        source.error_message = str(e)
        await db.commit()
        raise


async def process_uploaded_file(
    source: KnowledgeSource,
    content: bytes,
    db: AsyncSession,
):
    """Process an uploaded file directly from memory."""
    try:
        source.status = SourceStatus.PROCESSING
        await db.commit()
        
        text = await extract_text(source.type, content)
        
        if not text or not text.strip():
            raise ValueError("No text content extracted from file")
        
        chunker = DocumentChunker()
        chunks = chunker.chunk_text(
            text,
            metadata={
                "source_id": str(source.id),
                "source_name": source.name,
                "source_type": source.type.value,
            },
        )
        
        if not chunks:
            raise ValueError("No chunks generated from text")
        
        embedder = Embedder()
        chunk_texts = [c.content for c in chunks]
        embeddings = await embedder.embed_texts(chunk_texts)
        
        for chunk, embedding in zip(chunks, embeddings):
            embedding_json = json.dumps(embedding) if embedding else None
            db_chunk = KnowledgeChunk(
                source_id=source.id,
                content=chunk.content,
                embedding=embedding_json,
                chunk_index=chunk.index,
                start_char=chunk.start_char,
                end_char=chunk.end_char,
                extra_data=chunk.metadata,
            )
            db.add(db_chunk)
        
        source.status = SourceStatus.COMPLETED
        source.chunk_count = len(chunks)
        source.processed_at = datetime.utcnow()
        await db.commit()
        
    except Exception as e:
        source.status = SourceStatus.FAILED
        source.error_message = str(e)
        await db.commit()
        raise


async def process_manual_text(source: KnowledgeSource, db: AsyncSession):
    """Process manually entered text content."""
    try:
        source.status = SourceStatus.PROCESSING
        await db.commit()
        
        text = source.content
        
        if not text or not text.strip():
            raise ValueError("No text content provided")
        
        chunker = DocumentChunker()
        chunks = chunker.chunk_text(
            text,
            metadata={
                "source_id": str(source.id),
                "source_name": source.name,
                "source_type": "manual",
            },
        )
        
        if not chunks:
            raise ValueError("No chunks generated from text")
        
        embedder = Embedder()
        chunk_texts = [c.content for c in chunks]
        embeddings = await embedder.embed_texts(chunk_texts)
        
        for chunk, embedding in zip(chunks, embeddings):
            embedding_json = json.dumps(embedding) if embedding else None
            db_chunk = KnowledgeChunk(
                source_id=source.id,
                content=chunk.content,
                embedding=embedding_json,
                chunk_index=chunk.index,
                start_char=chunk.start_char,
                end_char=chunk.end_char,
                extra_data=chunk.metadata,
            )
            db.add(db_chunk)
        
        source.status = SourceStatus.COMPLETED
        source.chunk_count = len(chunks)
        source.processed_at = datetime.utcnow()
        await db.commit()
        
    except Exception as e:
        source.status = SourceStatus.FAILED
        source.error_message = str(e)
        await db.commit()
        raise


async def process_faq_source(source: KnowledgeSource, db: AsyncSession):
    """Process FAQ source: one chunk per Q&A pair for precise retrieval."""
    try:
        source.status = SourceStatus.PROCESSING
        await db.commit()

        extra = source.extra_data or {}
        faq_entries = extra.get("faq_entries") or []

        if not faq_entries:
            raise ValueError("No FAQ entries provided")

        embedder = Embedder()
        chunk_index = 0

        for entry in faq_entries:
            q = (entry.get("question") or "").strip()
            a = (entry.get("answer") or "").strip()
            if not q and not a:
                continue
            content = f"Question: {q}\nAnswer: {a}" if q and a else (q or a)
            chunk_texts = [content]
            embeddings = await embedder.embed_texts(chunk_texts)
            embedding_json = json.dumps(embeddings[0]) if embeddings else None
            db_chunk = KnowledgeChunk(
                source_id=source.id,
                content=content,
                embedding=embedding_json,
                chunk_index=chunk_index,
                extra_data={"question": q, "answer": a},
            )
            db.add(db_chunk)
            chunk_index += 1

        source.status = SourceStatus.COMPLETED
        source.chunk_count = chunk_index
        source.processed_at = datetime.utcnow()
        await db.commit()

    except Exception as e:
        source.status = SourceStatus.FAILED
        source.error_message = str(e)
        await db.commit()
        raise


async def extract_text(source_type: SourceType, content: bytes) -> str:
    """Extract text from file content based on type."""
    if source_type == SourceType.TXT:
        return content.decode('utf-8', errors='ignore')
    
    elif source_type == SourceType.MARKDOWN:
        return content.decode('utf-8', errors='ignore')
    
    elif source_type == SourceType.PDF:
        return await extract_pdf_text(content)
    
    elif source_type == SourceType.DOCX:
        return await extract_docx_text(content)
    
    elif source_type in (SourceType.PPTX):
        return await extract_pptx_text(content)
    
    else:
        raise ValueError(f"Unsupported source type: {source_type}")


async def extract_pdf_text(content: bytes) -> str:
    """Extract text from PDF content."""
    from pypdf import PdfReader
    
    reader = PdfReader(io.BytesIO(content))
    text_parts = []
    
    for page in reader.pages:
        text = page.extract_text()
        if text:
            text_parts.append(text)
    
    return "\n\n".join(text_parts)


async def extract_docx_text(content: bytes) -> str:
    """Extract text from DOCX content."""
    from docx import Document
    
    doc = Document(io.BytesIO(content))
    text_parts = []
    
    for paragraph in doc.paragraphs:
        if paragraph.text.strip():
            text_parts.append(paragraph.text)
    
    return "\n\n".join(text_parts)

async def extract_pptx_text(content: bytes) -> str:
    """Extract text from PPTX content."""
    
    prs = Presentation(io.BytesIO(content))
    text_parts = []
    
    for slide_num, slide in enumerate(prs.slides, 1):
        slide_text = []
        slide_text.append(f"--- Slide {slide_num} ---")
        
        for shape in slide.shapes:
            if hasattr(shape, "text") and shape.text.strip():
                slide_text.append(shape.text)
            
            if shape.has_table:
                table = shape.table
                for row in table.rows:
                    row_text = []
                    for cell in row.cells:
                        if cell.text.strip():
                            row_text.append(cell.text.strip())
                    if row_text:
                        slide_text.append(" | ".join(row_text))
        
        if len(slide_text) > 1:
            text_parts.append("\n".join(slide_text))
    
    return "\n\n".join(text_parts)


# ============ Web Crawling Functions ============

def get_base_domain(url: str) -> str:
    """Extract the base domain from a URL."""
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}"


def is_same_domain(url: str, base_url: str) -> bool:
    """Check if a URL belongs to the same domain as the base URL."""
    parsed_url = urlparse(url)
    parsed_base = urlparse(base_url)
    return parsed_url.netloc == parsed_base.netloc


def normalize_url(url: str) -> str:
    """Normalize URL by removing fragments and trailing slashes."""
    parsed = urlparse(url)
    # Remove fragment
    normalized = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
    # Remove trailing slash for consistency
    if normalized.endswith('/') and len(parsed.path) > 1:
        normalized = normalized[:-1]
    return normalized


def is_valid_page_url(url: str) -> bool:
    """Check if URL is a valid page (not a file, image, etc.)."""
    parsed = urlparse(url)
    path = parsed.path.lower()
    
    # Skip common non-page extensions
    skip_extensions = [
        '.doc', '.docx', '.xls', '.xlsx', '.ppt'
        '.zip', '.rar', '.tar', '.gz',
        '.jpg', '.jpeg', '.png', '.gif', '.svg', '.webp', '.ico',
        '.mp3', '.mp4', '.avi', '.mov', '.wmv',
        '.css', '.js', '.json', '.xml', '.rss',
        '.exe', '.dmg', '.apk',
    ]
    
    for ext in skip_extensions:
        if path.endswith(ext):
            return False
    
    return True


async def fetch_page(url: str, client) -> Optional[dict]:
    """
    Fetch a single page and extract its content and links.
    
    Returns:
        dict with 'text', 'title', 'links' or None if failed
    """
    from bs4 import BeautifulSoup
    
    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        }
        
        response = await client.get(url, headers=headers, follow_redirects=True)
        response.raise_for_status()
        
        # Only process HTML pages
        content_type = response.headers.get('content-type', '')
        if 'text/html' not in content_type.lower():
            return None
        
        soup = BeautifulSoup(response.text, 'lxml')
        
        # Get page title
        title = soup.title.string if soup.title else url
        
        # Extract all links before removing elements
        links = []
        for a_tag in soup.find_all('a', href=True):
            href = a_tag['href']
            # Convert relative URLs to absolute
            full_url = urljoin(url, href)
            links.append(full_url)
        
        # Remove non-content elements
        for element in soup(['script', 'style', 'nav', 'footer', 'header', 'aside', 'noscript', 'form']):
            element.decompose()
        
        # Try to find main content area
        main_content = (
            soup.find('main') or 
            soup.find('article') or 
            soup.find('div', class_='content') or 
            soup.find('div', id='content') or
            soup.body
        )
        
        if main_content:
            text = main_content.get_text(separator='\n', strip=True)
        else:
            text = soup.get_text(separator='\n', strip=True)
        
        # Clean up text
        lines = [line.strip() for line in text.split('\n') if line.strip()]
        text = '\n'.join(lines)
        
        return {
            'text': text,
            'title': title,
            'links': links,
            'url': str(response.url),  # Final URL after redirects
        }
        
    except Exception as e:
        print(f"Failed to fetch {url}: {e}")
        return None


async def crawl_site(
    start_url: str,
    max_depth: int = 1,
    max_pages: int = 20,
    progress_callback: Optional[callable] = None,
) -> List[dict]:
    """
    Crawl a website starting from the given URL.
    
    Args:
        start_url: The starting URL to crawl
        max_depth: Maximum depth to crawl (0 = only start page, 1 = start + direct links, etc.)
        max_pages: Maximum number of pages to crawl
        progress_callback: Optional async callback for progress updates
        
    Returns:
        List of page data dicts with 'url', 'title', 'text'
    """
    import httpx
    
    base_domain = get_base_domain(start_url)
    visited: Set[str] = set()
    pages: List[dict] = []
    errors: List[str] = []
    discovered_urls: Set[str] = {normalize_url(start_url)}
    
    # Queue: (url, depth)
    queue: List[tuple] = [(normalize_url(start_url), 0)]
    
    async def report_progress(current_url: str = None, status: str = "crawling"):
        if progress_callback:
            await progress_callback({
                "type": "progress",
                "status": status,
                "pages_discovered": len(discovered_urls),
                "pages_crawled": len(pages),
                "pages_indexed": 0,  # Will be updated during indexing
                "current_url": current_url,
                "errors": errors[-5:],  # Last 5 errors
            })
    
    await report_progress(start_url, "discovering")
    
    async with httpx.AsyncClient(timeout=30.0) as client:
        while queue and len(pages) < max_pages:
            current_url, depth = queue.pop(0)
            
            # Skip if already visited
            if current_url in visited:
                continue
            
            # Skip external URLs
            if not is_same_domain(current_url, base_domain):
                continue
            
            # Skip non-page URLs
            if not is_valid_page_url(current_url):
                continue
            
            visited.add(current_url)
            
            # Report progress
            await report_progress(current_url, "crawling")
            
            # Fetch the page
            page_data = await fetch_page(current_url, client)
            
            if page_data and page_data['text']:
                pages.append({
                    'url': page_data['url'],
                    'title': page_data['title'],
                    'text': page_data['text'],
                })
                
                # Add links to queue if we haven't reached max depth
                if depth < max_depth:
                    for link in page_data['links']:
                        normalized_link = normalize_url(link)
                        if (
                            normalized_link not in visited and
                            normalized_link not in discovered_urls and
                            is_same_domain(normalized_link, base_domain) and
                            is_valid_page_url(normalized_link)
                        ):
                            discovered_urls.add(normalized_link)
                            queue.append((normalized_link, depth + 1))
            else:
                errors.append(f"Failed to fetch: {current_url}")
    
    await report_progress(None, "completed")
    return pages


async def crawl_and_process(source_id: str, db: AsyncSession):
    """Crawl a web URL and process the content."""
    result = await db.execute(
        select(KnowledgeSource).where(KnowledgeSource.id == source_id)
    )
    source = result.scalar_one_or_none()
    
    if not source or not source.url:
        return
    
    await crawl_and_process_inline(source, db)


async def crawl_and_process_inline(
    source: KnowledgeSource,
    db: AsyncSession,
    max_depth: int = 1,
    max_pages: int = 20,
    progress_callback: Optional[callable] = None,
):
    """
    Crawl a website and process all discovered pages.
    
    Args:
        source: The KnowledgeSource record
        db: Database session
        max_depth: Maximum crawl depth (0 = single page, 1 = page + direct links, etc.)
        max_pages: Maximum number of pages to crawl
        progress_callback: Optional async callback for progress updates
    """
    if not source.url:
        raise ValueError("No URL provided for web crawl")
    
    try:
        source.status = SourceStatus.PROCESSING
        # Update crawl progress tracking
        source.crawl_progress = {
            "pages_discovered": 0,
            "pages_crawled": 0,
            "pages_indexed": 0,
            "errors": [],
        }
        await db.commit()
        
        # Get crawl settings from extra_data if available
        extra_data = source.extra_data or {}
        crawl_depth = extra_data.get('max_depth', max_depth)
        crawl_max_pages = extra_data.get('max_pages', max_pages)
        
        # Crawl the site with progress callback
        pages = await crawl_site(
            start_url=source.url,
            max_depth=crawl_depth,
            max_pages=crawl_max_pages,
            progress_callback=progress_callback,
        )
        
        if not pages:
            raise ValueError("No pages could be crawled from the URL")
        
        # Combine all page content with clear separators
        all_text_parts = []
        crawled_urls = []
        
        for page in pages:
            page_header = f"\n{'='*60}\nPage: {page['title']}\nURL: {page['url']}\n{'='*60}\n"
            all_text_parts.append(page_header + page['text'])
            crawled_urls.append(page['url'])
        
        combined_text = "\n\n".join(all_text_parts)
        
        if not combined_text.strip():
            raise ValueError("No text content extracted from crawled pages")
        
        # Chunk and embed
        chunker = DocumentChunker()
        chunks = chunker.chunk_text(
            combined_text,
            metadata={
                "source_id": str(source.id),
                "source_name": source.name,
                "source_type": "web_crawl",
                "start_url": source.url,
                "pages_crawled": len(pages),
            },
        )
        
        embedder = Embedder()
        chunk_texts = [c.content for c in chunks]
        embeddings = await embedder.embed_texts(chunk_texts)
        
        for chunk, embedding in zip(chunks, embeddings):
            embedding_json = json.dumps(embedding) if embedding else None
            db_chunk = KnowledgeChunk(
                source_id=source.id,
                content=chunk.content,
                embedding=embedding_json,
                chunk_index=chunk.index,
                start_char=chunk.start_char,
                end_char=chunk.end_char,
                extra_data=chunk.metadata,
            )
            db.add(db_chunk)
        
        # Update source with crawl info
        source.status = SourceStatus.COMPLETED
        source.chunk_count = len(chunks)
        source.extra_data = {
            **(source.extra_data or {}),
            "pages_crawled": len(pages),
            "crawled_urls": crawled_urls,
            "max_depth": crawl_depth,
            "max_pages": crawl_max_pages,
        }
        source.processed_at = datetime.utcnow()
        await db.commit()
        
    except Exception as e:
        source.status = SourceStatus.FAILED
        source.error_message = str(e)
        await db.commit()
        raise


async def resync_source(source: KnowledgeSource, db: AsyncSession, content: Optional[bytes] = None):
    """Re-sync/re-process a knowledge source."""
    from sqlalchemy import delete
    await db.execute(
        delete(KnowledgeChunk).where(KnowledgeChunk.source_id == source.id)
    )
    
    source.status = SourceStatus.PENDING
    source.error_message = None
    source.chunk_count = 0
    source.version += 1
    await db.commit()
    
    if source.type == SourceType.WEB_CRAWL:
        await crawl_and_process_inline(source, db)
    elif source.type == SourceType.MANUAL:
        await process_manual_text(source, db)
    elif content:
        await process_uploaded_file(source, content, db)
    else:
        source.status = SourceStatus.FAILED
        source.error_message = "Cannot resync file-based source without content. Please re-upload the file."
        await db.commit()
