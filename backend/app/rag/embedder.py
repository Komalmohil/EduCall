"""Embedding utilities for RAG."""

from typing import List, Optional
import asyncio
import logging

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

# OpenAI path: use LLM provider's embed (for text-embedding-3-small, etc.)
_OPENAI_EMBEDDING_DIM = 1536


async def _embed_via_ollama(texts: List[str], base_url: str, model: str) -> List[List[float]]:
    """
    Call Ollama's /api/embed (modern API). Uses "input" (string or array) and returns "embeddings".
    Supports bge-m3, nomic-embed-text, etc. Single request for batch when possible.
    """
    base_url = base_url.rstrip("/")
    # Ollama modern API: /api/embed (not /api/embeddings), body: model + input (string or array)
    url = f"{base_url}/api/embed"
    inputs = [t or " " for t in texts]
    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            # Batch: send array of strings; Ollama returns embeddings array
            r = await client.post(
                url,
                json={"model": model, "input": inputs if len(inputs) > 1 else inputs[0]},
            )
            r.raise_for_status()
            data = r.json()
            emb_list = data.get("embeddings") or data.get("embedding")
            if emb_list is None:
                raise ValueError("Ollama response missing 'embeddings'")
            # Single input returns one embedding; ensure we have a list of lists
            if isinstance(emb_list, list) and emb_list and not isinstance(emb_list[0], list):
                emb_list = [emb_list]
            return [list(e) for e in emb_list]
    except Exception as e:
        logger.warning("Ollama embed failed (model=%s): %s", model, e)
        return [[] for _ in inputs]


def _is_ollama_embedding() -> bool:
    return (getattr(settings, "embedding_provider", "openai") or "openai").strip().lower() == "ollama"


class Embedder:
    """Generate embeddings for text chunks (OpenAI or Ollama)."""

    def __init__(self, batch_size: int = 100):
        self.batch_size = batch_size
        self._use_ollama = _is_ollama_embedding()
        if self._use_ollama:
            self.embedding_dim = getattr(settings, "ollama_embedding_dim", 1024)
            self._ollama_base_url = getattr(settings, "ollama_base_url", "http://localhost:11434")
            self._ollama_model = getattr(settings, "ollama_embedding_model", "nomic-embed-text")
            self.llm = None
        else:
            from app.llm.factory import get_llm_provider
            self.llm = get_llm_provider()
            self.embedding_dim = _OPENAI_EMBEDDING_DIM

    async def embed_texts(self, texts: List[str]) -> List[List[float]]:
        """
        Generate embeddings for a list of texts.
        """
        if not texts:
            return []

        if self._use_ollama:
            if len(texts) > 1:
                logger.info("Embedding %d chunks via Ollama", len(texts))
            all_embeddings = []
            for i in range(0, len(texts), self.batch_size):
                batch = texts[i : i + self.batch_size]
                embeddings = await _embed_via_ollama(
                    batch,
                    base_url=self._ollama_base_url,
                    model=self._ollama_model,
                )
                all_embeddings.extend(embeddings)
                if i + self.batch_size < len(texts):
                    await asyncio.sleep(0.05)
            return all_embeddings

        # OpenAI path
        all_embeddings = []
        for i in range(0, len(texts), self.batch_size):
            batch = texts[i : i + self.batch_size]
            embeddings = await self.llm.embed(batch)
            all_embeddings.extend(embeddings)
            if i + self.batch_size < len(texts):
                await asyncio.sleep(0.1)
        return all_embeddings

    async def embed_single(self, text: str) -> List[float]:
        """Generate embedding for a single text."""
        embeddings = await self.embed_texts([text])
        return embeddings[0] if embeddings else []

    def get_dimension(self) -> int:
        """Get the embedding dimension."""
        return self.embedding_dim


def create_embedder(**kwargs) -> Embedder:
    """Create an embedder with the given settings."""
    return Embedder(**kwargs)
