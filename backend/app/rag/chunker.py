"""Text chunking utilities for RAG."""

from typing import List, Dict, Any
from dataclasses import dataclass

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

        if self.chunk_overlap >= self.chunk_size:
            # Prevent infinite loops in overlap logic.
            self.chunk_overlap = max(0, self.chunk_size // 4)

        self._separators = ["\n\n", "\n", ". ", " ", ""]

    def _split_text(self, text: str) -> List[str]:
        """
        A lightweight RecursiveCharacterTextSplitter-style implementation.
        Prefer splitting on larger separators, then fallback to hard slicing.
        """
        if not text:
            return []

        max_len = int(self.chunk_size)
        overlap = int(self.chunk_overlap)

        def hard_chunks(s: str) -> List[str]:
            out: List[str] = []
            step = max(1, max_len - overlap)
            i = 0
            while i < len(s):
                out.append(s[i : i + max_len])
                i += step
            return [c.strip() for c in out if c.strip()]

        chunks: List[str] = []
        remaining = [text]
        for sep in self._separators:
            next_remaining: List[str] = []
            for part in remaining:
                if len(part) <= max_len:
                    chunks.append(part)
                    continue
                if sep == "":
                    chunks.extend(hard_chunks(part))
                    continue

                pieces = part.split(sep)
                buf = ""
                for idx, piece in enumerate(pieces):
                    candidate = (buf + (sep if buf else "") + piece) if piece else buf
                    if len(candidate) <= max_len:
                        buf = candidate
                        continue

                    if buf.strip():
                        next_remaining.append(buf)
                    buf = piece
                if buf.strip():
                    next_remaining.append(buf)
            remaining = next_remaining
            chunks = [c.strip() for c in chunks if c.strip()]
            if not remaining:
                break

        # Some parts may still be > max_len if separators couldn't reduce them enough
        final: List[str] = []
        for c in chunks + remaining:
            if len(c) <= max_len:
                final.append(c.strip())
            else:
                final.extend(hard_chunks(c))
        return [c for c in final if c]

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
        raw_chunks = self._split_text(text)
        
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
