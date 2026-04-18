"""Tests for RAG system."""

import pytest
from app.rag.chunker import DocumentChunker, Chunk


def test_chunker_creation():
    """Test DocumentChunker creation."""
    chunker = DocumentChunker(chunk_size=500, chunk_overlap=50)
    assert chunker.chunk_size == 500
    assert chunker.chunk_overlap == 50


def test_chunk_text():
    """Test text chunking."""
    chunker = DocumentChunker(chunk_size=100, chunk_overlap=20)
    
    text = "This is a test document. " * 20
    chunks = chunker.chunk_text(text)
    
    assert len(chunks) > 0
    assert all(isinstance(c, Chunk) for c in chunks)
    assert all(len(c.content) <= chunker.chunk_size + 50 for c in chunks)


def test_chunk_with_metadata():
    """Test chunking with metadata."""
    chunker = DocumentChunker(chunk_size=100, chunk_overlap=20)
    
    text = "Test content for chunking."
    metadata = {"source": "test", "page": 1}
    
    chunks = chunker.chunk_text(text, metadata=metadata)
    
    assert len(chunks) >= 1
    assert chunks[0].metadata.get("source") == "test"


def test_chunk_indices():
    """Test chunk indices are sequential."""
    chunker = DocumentChunker(chunk_size=50, chunk_overlap=10)
    
    text = "A" * 200
    chunks = chunker.chunk_text(text)
    
    indices = [c.index for c in chunks]
    assert indices == list(range(len(chunks)))


def test_empty_text():
    """Test chunking empty text."""
    chunker = DocumentChunker()
    chunks = chunker.chunk_text("")
    assert len(chunks) == 0


def test_short_text():
    """Test chunking text shorter than chunk size."""
    chunker = DocumentChunker(chunk_size=1000)
    text = "Short text"
    chunks = chunker.chunk_text(text)
    
    assert len(chunks) == 1
    assert chunks[0].content == text


def test_chunk_with_sections():
    """Test chunking with section detection."""
    chunker = DocumentChunker(chunk_size=200, chunk_overlap=20)
    
    text = """# Section 1
This is the first section content.

# Section 2
This is the second section content.
"""
    
    chunks = chunker.chunk_with_sections(text)
    assert len(chunks) >= 1
