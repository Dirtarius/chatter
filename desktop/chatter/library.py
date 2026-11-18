from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from chatter.chunking import Chunk, chunk_document
from chatter.embeddings import Embedder, HashingEmbedder
from chatter.extract import extract_bytes
from chatter.retrieve import Hit, retrieve


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@dataclass
class StoredDocument:
    id: str
    name: str
    text: str
    chars: int
    added: str
    truncated: bool = False

    def public(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "chars": self.chars,
            "added": self.added,
            "truncated": self.truncated,
        }


class Library:
    def __init__(self, path: Path, embedder: Embedder | None = None):
        self.path = path
        self.embedder = embedder or HashingEmbedder()
        self.documents: list[StoredDocument] = []
        self.chunks: list[Chunk] = []
        self.vectors: dict[str, list[float]] = {}
        self.load()

    def load(self) -> None:
        if not self.path.is_file():
            return
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        self.documents = [
            StoredDocument(
                id=item["id"],
                name=item["name"],
                text=item["text"],
                chars=int(item.get("chars") or len(item["text"])),
                added=item.get("added") or "",
                truncated=bool(item.get("truncated")),
            )
            for item in raw.get("documents", [])
        ]
        self.chunks = [
            Chunk(
                id=item["id"],
                doc_id=item["docId"],
                doc_name=item["docName"],
                index=int(item["index"]),
                text=item["text"],
                start=int(item["start"]),
                end=int(item["end"]),
            )
            for item in raw.get("chunks", [])
        ]
        stored_name = raw.get("embedder")
        stored_vectors = raw.get("vectors") or {}
        if stored_name == self.embedder.name and stored_vectors:
            self.vectors = {key: [float(v) for v in value] for key, value in stored_vectors.items()}
        else:
            self._reembed()
            self.save()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "embedder": self.embedder.name,
            "documents": [
                {
                    "id": doc.id,
                    "name": doc.name,
                    "text": doc.text,
                    "chars": doc.chars,
                    "added": doc.added,
                    "truncated": doc.truncated,
                }
                for doc in self.documents
            ],
            "chunks": [
                {
                    "id": chunk.id,
                    "docId": chunk.doc_id,
                    "docName": chunk.doc_name,
                    "index": chunk.index,
                    "text": chunk.text,
                    "start": chunk.start,
                    "end": chunk.end,
                }
                for chunk in self.chunks
            ],
            "vectors": {
                key: [round(value, 6) for value in vec] for key, vec in self.vectors.items()
            },
        }
        partial = self.path.with_suffix(".json.part")
        partial.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        partial.replace(self.path)

    def add_text(self, name: str, text: str) -> StoredDocument:
        clean_name = Path(name).name.strip() or "note.md"
        doc_id = "doc_" + uuid.uuid4().hex[:12]
        chunks, truncated = chunk_document(doc_id, clean_name, text)
        doc = StoredDocument(
            id=doc_id,
            name=clean_name,
            text=text.strip(),
            chars=len(text.strip()),
            added=_now(),
            truncated=truncated,
        )
        self.documents.append(doc)
        self.chunks.extend(chunks)
        for chunk in chunks:
            self.vectors[chunk.id] = self.embedder.embed(chunk.text)
        self.save()
        return doc

    def add_bytes(self, name: str, data: bytes) -> StoredDocument:
        return self.add_text(name, extract_bytes(name, data))

    def delete(self, doc_id: str) -> bool:
        before = len(self.documents)
        self.documents = [doc for doc in self.documents if doc.id != doc_id]
        if len(self.documents) == before:
            return False
        removed = [chunk.id for chunk in self.chunks if chunk.doc_id == doc_id]
        self.chunks = [chunk for chunk in self.chunks if chunk.doc_id != doc_id]
        for chunk_id in removed:
            self.vectors.pop(chunk_id, None)
        self.save()
        return True

    def get(self, doc_id: str) -> StoredDocument | None:
        for doc in self.documents:
            if doc.id == doc_id:
                return doc
        return None

    def search(self, query: str, k: int = 4) -> list[Hit]:
        if not self.chunks:
            return []
        vectors = [self.vectors.get(chunk.id) or [0.0] * self.embedder.dim for chunk in self.chunks]
        return retrieve(self.embedder.embed(query), self.chunks, vectors, k=k)

    def _reembed(self) -> None:
        self.vectors = {chunk.id: self.embedder.embed(chunk.text) for chunk in self.chunks}
