"""Ollama-based embedding client for RAG (when EMBEDDING_PROVIDER=ollama)."""

import logging
from typing import List, Optional

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

# nomic-embed-text and similar Ollama embedding models typically use 768 dimensions
OLLAMA_EMBEDDING_DIM = 768


class OllamaEmbedder:
    """Generate embeddings via local Ollama API (e.g. nomic-embed-text)."""

    def __init__(
        self,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        embedding_dim: int = OLLAMA_EMBEDDING_DIM,
    ):
        self.base_url = (base_url or settings.ollama_base_url).rstrip("/")
        self.model = model or settings.ollama_embedding_model
        self.embedding_dim = embedding_dim

    async def embed_texts(self, texts: List[str]) -> List[List[float]]:
        """Generate embeddings for a list of texts via POST /api/embed."""
        if not texts:
            return []
        url = f"{self.base_url}/api/embed"
        payload = {"model": self.model, "input": texts if len(texts) > 1 else texts[0]}
        async with httpx.AsyncClient(timeout=60.0) as client:
            try:
                resp = await client.post(url, json=payload)
                resp.raise_for_status()
                data = resp.json()
            except httpx.HTTPError as e:
                logger.exception("Ollama embed request failed: %s", e)
                raise
        embeddings = data.get("embeddings")
        if embeddings is not None:
            return embeddings
        # Single input may return one vector under "embedding"
        emb = data.get("embedding")
        return [emb] if emb is not None else []

    async def embed_single(self, text: str) -> List[float]:
        """Generate embedding for a single text."""
        results = await self.embed_texts([text])
        return results[0] if results else []

    def get_dimension(self) -> int:
        """Return the embedding dimension (e.g. 768 for nomic-embed-text)."""
        return self.embedding_dim
