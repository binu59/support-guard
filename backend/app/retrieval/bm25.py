"""BM25 retriever over in-memory policy chunks. Swap via the Retriever protocol."""

from __future__ import annotations

from pathlib import Path

from rank_bm25 import BM25Okapi

from app.retrieval.base import PolicyChunk
from app.retrieval.chunking import load_policy_chunks, tokenize


class BM25Retriever:
    def __init__(self, chunks: list[PolicyChunk] | None = None, policies_dir: Path | None = None) -> None:
        self._chunks = chunks if chunks is not None else load_policy_chunks(policies_dir)
        corpus = [tokenize(chunk.text) for chunk in self._chunks]
        # Empty corpus would crash BM25Okapi; policies are always present in-app.
        self._bm25 = BM25Okapi(corpus) if any(corpus) else None

    @property
    def chunks(self) -> list[PolicyChunk]:
        return self._chunks

    def retrieve(self, query: str, top_k: int = 4) -> list[PolicyChunk]:
        tokens = tokenize(query or "")
        if not tokens or self._bm25 is None or not self._chunks:
            return []
        scores = self._bm25.get_scores(tokens)
        ranked = sorted(
            zip(scores, self._chunks, strict=True),
            key=lambda pair: pair[0],
            reverse=True,
        )
        results: list[PolicyChunk] = []
        for score, chunk in ranked:
            if score <= 0:
                break
            results.append(
                PolicyChunk(
                    document=chunk.document,
                    section=chunk.section,
                    text=chunk.text,
                    score=float(score),
                )
            )
            if len(results) >= top_k:
                break
        return results
