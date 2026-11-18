from __future__ import annotations

import math
from dataclasses import dataclass

from chatter.chunking import Chunk


@dataclass(frozen=True)
class Hit:
    n: int
    score: float
    chunk: Chunk


def cosine(a: list[float], b: list[float]) -> float:
    if len(a) != len(b) or not a:
        return 0.0
    dot = 0.0
    na = 0.0
    nb = 0.0
    for x, y in zip(a, b):
        dot += x * y
        na += x * x
        nb += y * y
    if na == 0 or nb == 0:
        return 0.0
    return dot / math.sqrt(na * nb)


def retrieve(
    query_vec: list[float],
    chunks: list[Chunk],
    vectors: list[list[float]],
    k: int = 4,
) -> list[Hit]:
    scored: list[tuple[float, Chunk]] = []
    for chunk, vec in zip(chunks, vectors):
        scored.append((cosine(query_vec, vec), chunk))
    scored.sort(key=lambda item: (-item[0], item[1].doc_name, item[1].index))
    hits: list[Hit] = []
    for score, chunk in scored:
        if score <= 0:
            break
        hits.append(Hit(n=len(hits) + 1, score=score, chunk=chunk))
        if len(hits) >= k:
            break
    return hits


def pack_hits(hits: list[Hit], budget_chars: int) -> list[Hit]:
    packed: list[Hit] = []
    used = 0
    for hit in hits:
        if hit.score <= 0:
            continue
        if packed and used + len(hit.chunk.text) > budget_chars:
            break
        packed.append(hit)
        used += len(hit.chunk.text)
    return [
        Hit(n=index, score=hit.score, chunk=hit.chunk)
        for index, hit in enumerate(packed, start=1)
    ]


def hit_dict(hit: Hit) -> dict:
    return {
        "n": hit.n,
        "docId": hit.chunk.doc_id,
        "docName": hit.chunk.doc_name,
        "text": hit.chunk.text,
        "score": round(hit.score, 4),
        "start": hit.chunk.start,
        "end": hit.chunk.end,
    }
