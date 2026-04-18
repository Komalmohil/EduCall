"""
Optional reranker for RAG: retrieve more candidates, rerank with a cross-encoder, send top N to LLM.
Improves relevance and allows fewer chunks (faster LLM) without losing answer quality.

Requires: pip install sentence-transformers
If not installed, rerank() returns the list unchanged.
"""

import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

_CROSS_ENCODER = None
_RERANKER_MODEL_NAME: Optional[str] = None
_RERANKER_UNAVAILABLE: bool = False  # True after we've tried and failed (e.g. not installed) — log once, skip work
_LOGGED_UNAVAILABLE: bool = False


def is_reranker_available(model_name: str) -> bool:
    """Return True if the reranker can run (model loaded or loadable). Caches result so we don't repeat import failures."""
    global _RERANKER_UNAVAILABLE, _LOGGED_UNAVAILABLE
    if _CROSS_ENCODER is not None and _RERANKER_MODEL_NAME == model_name:
        return True
    if _RERANKER_UNAVAILABLE:
        return False
    enc = _get_cross_encoder(model_name)
    return enc is not None


def load_reranker_model(model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2") -> bool:
    """Load the cross-encoder model (e.g. at startup) so first request doesn't pay 2–5s. Returns True if loaded."""
    return _get_cross_encoder(model_name) is not None


def _get_cross_encoder(model_name: str):
    """Lazy-load cross-encoder (sync, may be slow on first use)."""
    global _CROSS_ENCODER, _RERANKER_MODEL_NAME, _RERANKER_UNAVAILABLE, _LOGGED_UNAVAILABLE
    if _CROSS_ENCODER is not None and _RERANKER_MODEL_NAME == model_name:
        return _CROSS_ENCODER
    if _RERANKER_UNAVAILABLE:
        return None
    try:
        from sentence_transformers import CrossEncoder
        _CROSS_ENCODER = CrossEncoder(model_name)
        _RERANKER_MODEL_NAME = model_name
        return _CROSS_ENCODER
    except ImportError:
        _RERANKER_UNAVAILABLE = True
        if not _LOGGED_UNAVAILABLE:
            _LOGGED_UNAVAILABLE = True
            logger.warning(
                "Reranker disabled: sentence-transformers not installed. "
                "Install with: pip install sentence-transformers"
            )
        return None
    except Exception as e:
        _RERANKER_UNAVAILABLE = True
        if not _LOGGED_UNAVAILABLE:
            _LOGGED_UNAVAILABLE = True
            logger.warning("Reranker disabled: failed to load cross-encoder %s: %s", model_name, e)
        return None


def rerank(
    query: str,
    results: List[Dict[str, Any]],
    top_n: int,
    model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2",
) -> List[Dict[str, Any]]:
    """
    Rerank retrieval results with a cross-encoder. Returns top_n results.
    If sentence-transformers is not available or results have <= top_n items, returns as-is.
    """
    if not results or len(results) <= top_n:
        return results[:top_n] if results else []
    encoder = _get_cross_encoder(model_name)
    if encoder is None:
        return results[:top_n]
    try:
        pairs = [(query, (r.get("content") or "").strip() or "") for r in results]
        scores = encoder.predict(pairs)
        if hasattr(scores, "tolist"):
            scores = scores.tolist()
        else:
            scores = list(scores)
        scored = list(zip(results, scores))
        scored.sort(key=lambda x: x[1], reverse=True)
        return [r for r, _ in scored[:top_n]]
    except Exception as e:
        logger.debug("Rerank failed, using original order: %s", e)
        return results[:top_n]
