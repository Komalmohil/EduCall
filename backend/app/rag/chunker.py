"""Text chunking utilities for RAG."""

from typing import List, Dict, Any
from dataclasses import dataclass

from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.config import settings


@dataclass
class Chunk:
    """A text chunk with metadata."""
    content: str
    index: int
    start_char: int
    end_char: int
    metadata: Dict[str, Any]


class DocumentChunker:
    """Split documents into chunks for embedding."""

    def __init__(
        self,
        chunk_size: int = None,
        chunk_overlap: int = None,
    ):
        self.chunk_size = chunk_size or settings.chunk_size
        self.chunk_overlap = chunk_overlap or settings.chunk_overlap
        
        self.splitter = RecursiveCharacterTextSplitter(
            chunk_size=self.chunk_size,
            chunk_overlap=self.chunk_overlap,
            length_function=len,
            separators=["\n\n", "\n", ". ", " ", ""],
        )

    def chunk_text(
        self,
        text: str,
        metadata: Dict[str, Any] = None,
    ) -> List[Chunk]:
        """
        Split text into chunks.
        
        Args:
            text: The text to chunk
            metadata: Optional metadata to attach to each chunk
            
        Returns:
            List of Chunk objects
        """
        # Split into raw chunks
        raw_chunks = self.splitter.split_text(text)
        
        chunks = []
        current_pos = 0
        
        for i, chunk_text in enumerate(raw_chunks):
            # Find position in original text
            start_char = text.find(chunk_text, current_pos)
            if start_char == -1:
                start_char = current_pos
            end_char = start_char + len(chunk_text)
            current_pos = start_char + 1  # Move forward for next search
            
            chunk = Chunk(
                content=chunk_text,
                index=i,
                start_char=start_char,
                end_char=end_char,
                metadata=metadata or {},
            )
            chunks.append(chunk)
        
        return chunks

    def chunk_with_sections(
        self,
        text: str,
        metadata: Dict[str, Any] = None,
    ) -> List[Chunk]:
        """
        Split text into chunks, preserving section context.
        
        This method tries to identify headings and attach them as metadata.
        """
        import re
        
        # Find sections (lines that look like headings)
        heading_pattern = r'^(#{1,6}\s+.+|[A-Z][^.!?]*[:\-])$'
        lines = text.split('\n')
        
        current_section = None
        section_text = []
        sections = []
        
        for line in lines:
            if re.match(heading_pattern, line.strip()):
                # Save previous section
                if section_text:
                    sections.append({
                        'heading': current_section,
                        'text': '\n'.join(section_text),
                    })
                current_section = line.strip()
                section_text = []
            else:
                section_text.append(line)
        
        # Don't forget last section
        if section_text:
            sections.append({
                'heading': current_section,
                'text': '\n'.join(section_text),
            })
        
        # Chunk each section
        all_chunks = []
        global_index = 0
        
        for section in sections:
            section_chunks = self.chunk_text(
                section['text'],
                metadata={
                    **(metadata or {}),
                    'section': section['heading'],
                },
            )
            
            # Update indices to be global
            for chunk in section_chunks:
                chunk.index = global_index
                global_index += 1
            
            all_chunks.extend(section_chunks)
        
        return all_chunks


def create_chunker(**kwargs) -> DocumentChunker:
    """Create a document chunker with the given settings."""
    return DocumentChunker(**kwargs)
