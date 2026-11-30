"""Split small markdown policy files on ## headings. No embeddings, tiny RAM."""

from __future__ import annotations

import re
from pathlib import Path

from app.retrieval.base import PolicyChunk

_HEADING = re.compile(r"^#{1,2}\s+(.*)$")
POLICIES_DIR = Path(__file__).resolve().parent.parent / "policies"


def tokenize(text: str) -> list[str]:
    return [tok for tok in re.findall(r"[a-z0-9]+", text.lower()) if tok]


def chunk_markdown(path: Path) -> list[PolicyChunk]:
    document = path.stem
    raw = path.read_text(encoding="utf-8")
    lines = raw.splitlines()

    chunks: list[PolicyChunk] = []
    section = document.replace("_", " ")
    buf: list[str] = []

    def flush() -> None:
        text = "\n".join(buf).strip()
        if not text:
            return
        chunks.append(PolicyChunk(document=document, section=section, text=text))

    for line in lines:
        match = _HEADING.match(line)
        if match:
            flush()
            buf = []
            section = match.group(1).strip()
            continue
        buf.append(line)
    flush()
    return chunks


def load_policy_chunks(policies_dir: Path | None = None) -> list[PolicyChunk]:
    directory = policies_dir or POLICIES_DIR
    chunks: list[PolicyChunk] = []
    for path in sorted(directory.glob("*.md")):
        chunks.extend(chunk_markdown(path))
    return chunks
