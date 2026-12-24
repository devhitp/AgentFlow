"""Deterministic character-based document chunker (~4 chars/token approximation).

Defaults:
- chunk_size_chars = 3200 (~800 tokens)
- chunk_overlap_chars = 480 (~120 tokens)
"""

from __future__ import annotations

from dataclasses import dataclass

from app.knowledge.extraction import ExtractedSegment


class ChunkingError(ValueError):
    """Raised when chunking parameters or chunk counts violate configured bounds."""


@dataclass(frozen=True, slots=True)
class TextChunk:
    """Single ordered text chunk with preserved source metadata."""

    chunk_index: int
    content: str
    page_number: int | None = None


def _find_split_point(text: str, start: int, end: int) -> int:
    """Prefer paragraph, newline, sentence, or whitespace boundary near end."""
    window_start = start + max(1, (end - start) // 2)
    for sep in ("\n\n", "\n", ". ", " "):
        idx = text.rfind(sep, window_start, end)
        if idx != -1 and idx > start:
            return idx + (1 if sep == ". " else 0)
    return end


def chunk_segments(
    segments: tuple[ExtractedSegment, ...] | list[ExtractedSegment],
    *,
    chunk_size_chars: int = 3200,
    chunk_overlap_chars: int = 480,
    max_chunks: int = 500,
) -> list[TextChunk]:
    """Deterministically split extracted segments into ordered overlapping chunks."""
    if chunk_size_chars <= 0:
        raise ChunkingError("chunk_size_chars must be positive")
    if chunk_overlap_chars < 0:
        raise ChunkingError("chunk_overlap_chars cannot be negative")
    if chunk_overlap_chars >= chunk_size_chars:
        raise ChunkingError("chunk_overlap_chars must be strictly smaller than chunk_size_chars")
    if max_chunks <= 0:
        raise ChunkingError("max_chunks must be positive")

    chunks: list[TextChunk] = []
    next_index = 0

    for segment in segments:
        text = segment.text.strip()
        if not text:
            continue

        start = 0
        length = len(text)
        while start < length:
            raw_end = min(start + chunk_size_chars, length)
            end = raw_end if raw_end == length else _find_split_point(text, start, raw_end)
            piece = text[start:end].strip()

            if piece:
                if next_index >= max_chunks:
                    raise ChunkingError(f"Document exceeds maximum allowed chunks ({max_chunks}).")
                chunks.append(
                    TextChunk(
                        chunk_index=next_index,
                        content=piece,
                        page_number=segment.page_number,
                    )
                )
                next_index += 1

            if end >= length:
                break

            next_start = max(start + 1, end - chunk_overlap_chars)
            # Align overlap start forward to a word boundary when safe.
            if next_start > 0 and not text[next_start - 1].isspace():
                space_idx = text.find(" ", next_start, end)
                if space_idx != -1 and space_idx + 1 < end:
                    next_start = space_idx + 1
            start = next_start

    return chunks
