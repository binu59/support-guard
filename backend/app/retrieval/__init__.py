from app.retrieval.base import PolicyChunk, Retriever
from app.retrieval.bm25 import BM25Retriever

_default: BM25Retriever | None = None


def get_retriever() -> Retriever:
    """Process-wide singleton so Render's 512MB RAM is not spent re-indexing."""
    global _default
    if _default is None:
        _default = BM25Retriever()
    return _default


def reset_retriever() -> None:
    global _default
    _default = None


__all__ = ["PolicyChunk", "Retriever", "BM25Retriever", "get_retriever", "reset_retriever"]
