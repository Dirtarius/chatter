from __future__ import annotations

import json
import math
from typing import Protocol

from chatter.paths import catalog_dir

# FNV-1a 32-bit, then a signed feature hash. The same function lives in the
# phone app so a test vector can be compared. This is the fallback index,
# used until the embedding model has been downloaded.
_OFFSET = 2166136261
_PRIME = 16777619
_DIM = 256

_TOKEN_CHARS = set("0123456789abcdefghijklmnopqrstuvwxyz")
# Built below from the catalog so Dutch letters (é, ë, ï) count as tokens.
_EXTRA = {chr(c) for c in range(0x00C0, 0x0250)}


def fnv1a(text: str) -> int:
    h = _OFFSET
    for byte in text.encode("utf-8"):
        h ^= byte
        h = (h * _PRIME) & 0xFFFFFFFF
    return h


def _is_token_char(ch: str) -> bool:
    return ch in _TOKEN_CHARS or ch in _EXTRA


def _load_stopwords() -> set[str]:
    path = catalog_dir() / "stopwords.json"
    return {word.casefold() for word in json.loads(path.read_text(encoding="utf-8"))}


_STOP = _load_stopwords()


def tokens(text: str) -> list[str]:
    words: list[str] = []
    buf: list[str] = []
    for ch in text.casefold():
        if _is_token_char(ch):
            buf.append(ch)
        elif buf:
            words.append("".join(buf))
            buf = []
    if buf:
        words.append("".join(buf))
    content = [word for word in words if word not in _STOP and len(word) > 1]
    if not content:
        content = [word for word in words if len(word) > 1]
    return content


def grams(text: str) -> list[str]:
    parts = tokens(text)
    out = list(parts)
    out.extend(f"{a}_{b}" for a, b in zip(parts, parts[1:]))
    return out


class Embedder(Protocol):
    name: str
    dim: int

    def embed(self, text: str) -> list[float]: ...


class HashingEmbedder:
    name = "hashing-v1"
    dim = _DIM

    def embed(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        for gram in grams(text):
            digest = fnv1a(gram)
            bucket = digest % self.dim
            sign = 1.0 if ((digest // self.dim) % 2) == 0 else -1.0
            vec[bucket] += sign
        norm = math.sqrt(sum(value * value for value in vec))
        if norm == 0:
            return vec
        return [value / norm for value in vec]

    def embed_many(self, texts: list[str]) -> list[list[float]]:
        return [self.embed(text) for text in texts]
