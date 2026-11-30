"""Retriever contract. BM25 is the default; embeddings can implement the same interface later."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class PolicyChunk:
    """One grounded source the agent is allowed to quote."""

    document: str
    section: str
    text: str
    score: float = 0.0

    def as_source_dict(self) -> dict[str, str]:
        return {
            "document": self.document,
            "section": self.section,
            "snippet": self.text.strip(),
        }


class Retriever(Protocol):
    def retrieve(self, query: str, top_k: int = 4) -> list[PolicyChunk]:
        """Return the highest-scoring policy chunks for an untrusted query string."""
        ...
