"""Knowledge base data models."""

import enum
from datetime import datetime
from uuid import uuid4

from sqlalchemy import Column, String, Text, DateTime, Integer, Enum, JSON, ForeignKey, LargeBinary, Float
from sqlalchemy.orm import relationship

from app.db.database import Base


class SourceType(str, enum.Enum):
    """Knowledge source type enum."""
    PDF = "pdf"
    DOCX = "docx"
    TXT = "txt"
    MARKDOWN = "markdown"
    WEB_CRAWL = "web_crawl"
    AUDIO = "audio"
    VIDEO = "video"
    # PPT = "ppt"
    PPTX = "pptx"
    MANUAL = "manual"  # For manually entered text/FAQs
    FAQ = "faq"  # Structured Q&A entries


class SourceStatus(str, enum.Enum):
    """Knowledge source processing status."""
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class CrawlStatus(str, enum.Enum):
    """Web crawl progress status."""
    IDLE = "idle"
    DISCOVERING = "discovering"
    CRAWLING = "crawling"
    INDEXING = "indexing"
    COMPLETED = "completed"
    FAILED = "failed"


class KnowledgeSource(Base):
    """Knowledge source model for tracking uploaded documents."""

    __tablename__ = "knowledge_sources"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    
    # Knowledge Base reference (required for new sources; legacy sources may be null)
    knowledge_base_id = Column(String(36), ForeignKey("knowledge_bases.id"), nullable=True)
    
    # Source info
    name = Column(String(255), nullable=False)
    type = Column(Enum(SourceType), nullable=False)
    
    # File location
    file_path = Column(Text, nullable=True)  # MinIO path
    original_filename = Column(String(255), nullable=True)
    file_size = Column(Integer, nullable=True)  # bytes
    
    # Web crawl specific
    url = Column(Text, nullable=True)
    
    # Manual text content (for FAQs and manually entered content)
    content = Column(Text, nullable=True)
    
    # Processing status
    status = Column(Enum(SourceStatus), default=SourceStatus.PENDING)
    error_message = Column(Text, nullable=True)
    
    # Web crawl progress tracking (use values so DB 'idle' matches CrawlStatus.IDLE)
    crawl_status = Column(
        Enum(CrawlStatus, values_callable=lambda x: [e.value for e in x]),
        default=CrawlStatus.IDLE,
    )
    crawl_progress = Column(JSON, default=dict)  # {pages_discovered, pages_crawled, pages_indexed, errors}
    
    # Extra data & tags
    extra_data = Column(JSON, default=dict)
    tags = Column(JSON, default=list)  # List of tags for filtering
    
    # Version control
    version = Column(Integer, default=1)
    
    # Stats
    chunk_count = Column(Integer, default=0)
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    processed_at = Column(DateTime, nullable=True)
    
    # Relationship
    knowledge_base = relationship("KnowledgeBase", back_populates="sources")

    def __repr__(self):
        return f"<KnowledgeSource {self.name} ({self.type.value})>"

    def to_dict(self):
        """Convert to dictionary."""
        return {
            "id": str(self.id),
            "knowledge_base_id": str(self.knowledge_base_id) if self.knowledge_base_id else None,
            "name": self.name,
            "type": self.type.value if self.type else None,
            "original_filename": self.original_filename,
            "file_size": self.file_size,
            "url": self.url,
            "content": self.content,
            "status": self.status.value if self.status else None,
            "error_message": self.error_message,
            "crawl_status": self.crawl_status.value if self.crawl_status else None,
            "crawl_progress": self.crawl_progress,
            "metadata": self.extra_data,
            "tags": self.tags,
            "version": self.version,
            "chunk_count": self.chunk_count,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            "processed_at": self.processed_at.isoformat() if self.processed_at else None,
        }


class KnowledgeChunk(Base):
    """Knowledge chunk model for storing embedded document segments."""

    __tablename__ = "knowledge_chunks"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    
    # Source reference
    source_id = Column(String(36), ForeignKey("knowledge_sources.id"), nullable=False)
    
    # Chunk content
    content = Column(Text, nullable=False)
    
    # Vector embedding stored as JSON string (for SQLite compatibility)
    # In PostgreSQL, use pgvector's Vector(1536) type
    embedding = Column(Text, nullable=True)  # JSON serialized embedding
    
    # Position in source
    chunk_index = Column(Integer, nullable=False)
    start_char = Column(Integer, nullable=True)
    end_char = Column(Integer, nullable=True)
    
    # Extra data for filtering and context
    extra_data = Column(JSON, default=dict)
    # Can include: page_number, section_title, heading, etc.
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f"<KnowledgeChunk {self.source_id}:{self.chunk_index}>"

    def to_dict(self):
        """Convert to dictionary."""
        return {
            "id": str(self.id),
            "source_id": str(self.source_id),
            "content": self.content,
            "chunk_index": self.chunk_index,
            "metadata": self.extra_data,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
