from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Chunk:
    id: str
    doc_id: str
    doc_name: str
    index: int
    text: str
    start: int
    end: int


def normalize(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n").strip()


def chunk_text(
    text: str,
    size: int = 900,
    overlap: int = 140,
) -> list[tuple[str, int, int]]:
    """Split text into windows that prefer to break on whitespace.

    Returns (piece, start, end) against the normalized text. Consecutive
    windows overlap, so a fact that sits on a boundary is still whole in
    one of them. A single window never grows past `size` except when the
    next whitespace is further away than `size` — then the cut is hard.
    """
    if size < 50:
        raise ValueError("chunk size must be at least 50 characters")
    if overlap < 0 or overlap >= size:
        raise ValueError("overlap must be zero or smaller than the chunk size")
    text = normalize(text)
    if not text:
        return []
    if len(text) <= size:
        return [(text, 0, len(text))]

    chunks: list[tuple[str, int, int]] = []
    start = 0
    n = len(text)
    while start < n:
        end = min(n, start + size)
        if end < n:
            window_from = start + size // 2
            window = text[window_from:end]
            snap_rel = max(window.rfind(" "), window.rfind("\n"))
            if snap_rel != -1:
                end = window_from + snap_rel
        if end <= start:
            end = min(n, start + size)

        piece_start = start
        while piece_start < end and text[piece_start].isspace():
            piece_start += 1
        piece_end = end
        while piece_end > piece_start and text[piece_end - 1].isspace():
            piece_end -= 1
        if piece_end > piece_start:
            chunks.append((text[piece_start:piece_end], piece_start, piece_end))

        if end >= n:
            break
        if overlap == 0:
            next_start = end
        else:
            next_start = max(start + 1, end - overlap)
            if next_start < n and not text[next_start].isspace():
                back = max(text.rfind(" ", start, next_start), text.rfind("\n", start, next_start))
                if back != -1 and back + 1 > start:
                    next_start = back + 1
        if next_start <= start:
            next_start = end if end > start else start + 1
        start = next_start
    return chunks


def chunk_document(
    doc_id: str,
    doc_name: str,
    text: str,
    size: int = 900,
    overlap: int = 140,
    limit: int = 400,
) -> tuple[list[Chunk], bool]:
    pieces = chunk_text(text, size=size, overlap=overlap)
    truncated = len(pieces) > limit
    chunks: list[Chunk] = []
    for index, (piece, start, end) in enumerate(pieces[:limit]):
        chunks.append(
            Chunk(
                id=f"{doc_id}:{index}",
                doc_id=doc_id,
                doc_name=doc_name,
                index=index,
                text=piece,
                start=start,
                end=end,
            )
        )
    return chunks, truncated


def plan_summary(text: str, budget: int) -> list[str]:
    """Pieces of a document that each fit in one small-model prompt."""
    text = normalize(text)
    if not text:
        return []
    if len(text) <= budget:
        return [text]
    parts = [piece for piece, _, _ in chunk_text(text, size=budget, overlap=0)]
    return parts[:6]
