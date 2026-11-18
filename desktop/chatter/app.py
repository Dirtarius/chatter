from __future__ import annotations

import base64
import json
import os
import threading
from pathlib import Path

from chatter import __version__
from chatter.catalog import load_catalog
from chatter.chunking import Chunk, plan_summary
from chatter.download import ChecksumError, download_file, sha256_file
from chatter.engine import install_engine, installed_binary
from chatter.i18n import t
from chatter.library import Library, StoredDocument
from chatter.llama_client import LlamaClient, LlamaError, LlamaProcess, MockClient
from chatter.paths import examples_dir
from chatter.prompts import build_messages
from chatter.ram import total_ram_gb
from chatter.retrieve import Hit, hit_dict, pack_hits
from chatter.select import context_size, select_model

MAX_TEXT = 2_000_000
MAX_BYTES = 20_000_000


class NoModelError(RuntimeError):
    pass


class Settings:
    def __init__(self, path: Path, locale: str = "en", model_id: str | None = None, grounded: bool = True):
        self.path = path
        self.locale = locale if locale in {"en", "nl"} else "en"
        self.model_id = model_id or None
        self.grounded = grounded

    @classmethod
    def load(cls, path: Path) -> Settings:
        if not path.is_file():
            return cls(path)
        raw = json.loads(path.read_text(encoding="utf-8"))
        return cls(
            path,
            locale=raw.get("locale") or "en",
            model_id=raw.get("modelId"),
            grounded=bool(raw.get("grounded", True)),
        )

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "locale": self.locale,
            "modelId": self.model_id,
            "grounded": self.grounded,
        }
        self.path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


class ChatterApp:
    def __init__(self, data_dir: Path, mock: bool = False):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.mock = mock
        self.catalog = load_catalog()
        self.settings = Settings.load(self.data_dir / "settings.json")
        self.library = Library(self.data_dir / "library.json")
        self.ram_gb = total_ram_gb()
        self.chat: LlamaProcess | None = None
        self.client: LlamaClient | None = None
        self.jobs: dict[str, dict] = {}
        self._lock = threading.Lock()
        self._start_lock = threading.Lock()

    def close(self) -> None:
        proc = self.chat
        self.chat = None
        self.client = None
        if proc:
            proc.stop()

    def selection(self):
        return select_model(self.catalog, self.ram_gb, self.settings.model_id)

    def model_path(self, spec) -> Path:
        return self.data_dir / "models" / spec.id / spec.file

    def embedding_path(self) -> Path:
        emb = self.catalog.embedding
        return self.data_dir / "models" / emb.id / emb.file

    def _present(self, path: Path, size: int) -> bool:
        return path.is_file() and path.stat().st_size == size

    def status(self) -> dict:
        selection = self.selection()
        automatic = select_model(self.catalog, self.ram_gb, None)
        models = []
        for spec in self.catalog.ordered():
            path = self.model_path(spec)
            models.append(
                {
                    "id": spec.id,
                    "name": spec.name,
                    "parameters": spec.parameters,
                    "quant": spec.quant,
                    "license": spec.license,
                    "bytes": spec.bytes,
                    "minRamGb": spec.min_ram_gb,
                    "repo": spec.repo,
                    "note": spec.note,
                    "downloaded": self._present(path, spec.bytes),
                    "recommended": spec.id == automatic.model.id,
                    "selected": spec.id == selection.model.id,
                }
            )
        emb = self.catalog.embedding
        emb_path = self.embedding_path()
        if self.mock:
            engine = "mock"
        elif self.client is not None and self.chat and self.chat.proc and self.chat.proc.poll() is None:
            engine = "llama"
        else:
            engine = "off"
        return {
            "version": __version__,
            "locale": self.settings.locale,
            "grounded": self.settings.grounded,
            "ramGb": None if self.ram_gb is None else round(self.ram_gb, 2),
            "selection": {
                "modelId": selection.model.id,
                "reason": selection.reason,
                "warning": selection.warning,
                "automatic": selection.automatic,
            },
            "models": models,
            "embedding": {
                "id": emb.id,
                "name": emb.name,
                "bytes": emb.bytes,
                "license": emb.license,
                "quant": emb.quant,
                "downloaded": self._present(emb_path, emb.bytes),
                "active": False,
                "note": emb.note,
            },
            "search": "embedding" if False else "hashing",
            "engine": engine,
            "engineInstalled": installed_binary(self.data_dir) is not None,
            "mock": self.mock,
            "documents": len(self.library.documents),
            "jobs": {key: dict(value) for key, value in self.jobs.items()},
        }

    def update_settings(self, body: dict) -> dict:
        model_changed = False
        with self._lock:
            if body.get("locale") in {"en", "nl"}:
                self.settings.locale = body["locale"]
            if "grounded" in body:
                self.settings.grounded = bool(body["grounded"])
            if "modelId" in body:
                incoming = body["modelId"]
                if incoming in (None, "", "auto"):
                    new_id = None
                else:
                    self.catalog.model(str(incoming))
                    new_id = str(incoming)
                if new_id != self.settings.model_id:
                    self.settings.model_id = new_id
                    model_changed = True
            self.settings.save()
        if model_changed:
            self.close()
        return self.status()

    def add_text(self, name: str, text: str) -> dict:
        if not text or not text.strip():
            raise ValueError("There is no text to keep.")
        if len(text) > MAX_TEXT:
            raise ValueError("That note is larger than Chatter will index in one go.")
        with self._lock:
            return self.library.add_text(name, text).public()

    def add_base64(self, name: str, data_b64: str) -> dict:
        try:
            data = base64.b64decode(data_b64, validate=True)
        except Exception as exc:
            raise ValueError("The file could not be read.") from exc
        if len(data) > MAX_BYTES:
            raise ValueError("That file is larger than 20 MB.")
        with self._lock:
            return self.library.add_bytes(name, data).public()

    def documents(self) -> list[dict]:
        with self._lock:
            return [doc.public() for doc in self.library.documents]

    def delete_document(self, doc_id: str) -> bool:
        with self._lock:
            return self.library.delete(doc_id)

    def import_examples(self) -> list[dict]:
        folder = examples_dir()
        added = []
        if not folder.is_dir():
            return added
        with self._lock:
            existing = {doc.name for doc in self.library.documents}
            for path in sorted(folder.iterdir()):
                if not path.is_file() or path.suffix.lower() not in {".md", ".txt", ".markdown"}:
                    continue
                if path.name in existing:
                    continue
                doc = self.library.add_bytes(path.name, path.read_bytes())
                added.append(doc.public())
        return added

    def start_download(self, model_id: str) -> None:
        if model_id in {self.catalog.embedding.id, "embedding"}:
            spec = self.catalog.embedding
            dest = self.embedding_path()
        else:
            spec = self.catalog.model(model_id)
            dest = self.model_path(spec)
        self._start_job(spec.id, lambda progress: download_file(spec.url, dest, spec.sha256, progress))

    def start_engine_install(self) -> None:
        self._start_job("engine", lambda progress: install_engine(self.data_dir, progress))

    def _start_job(self, key: str, work) -> None:
        with self._lock:
            current = self.jobs.get(key)
            if current and current.get("status") == "running":
                return
            self.jobs[key] = {"status": "running", "done": 0, "total": 0, "error": None}

        def progress(done: int, total: int) -> None:
            with self._lock:
                job = self.jobs.get(key)
                if job is not None:
                    job["done"] = done
                    job["total"] = total

        def run() -> None:
            try:
                work(progress)
            except Exception as exc:
                with self._lock:
                    self.jobs[key]["status"] = "error"
                    self.jobs[key]["error"] = str(exc)
                return
            with self._lock:
                self.jobs[key]["status"] = "done"

        threading.Thread(target=run, name=f"chatter-{key}", daemon=True).start()

    def writer(self):
        if self.mock:
            return MockClient(), "mock"
        with self._start_lock:
            if self.client is not None and self.chat and self.chat.proc and self.chat.proc.poll() is None:
                return self.client, "llama"
            selection = self.selection()
            path = self.model_path(selection.model)
            if not self._present(path, selection.model.bytes):
                return None, "off"
            binary = installed_binary(self.data_dir)
            if binary is None:
                return None, "no-engine"
            actual = sha256_file(path)
            if actual != selection.model.sha256:
                path.unlink(missing_ok=True)
                raise ChecksumError(selection.model.sha256, actual)
            threads = max(1, min(4, os.cpu_count() or 2))
            proc = LlamaProcess(
                binary=binary,
                model=path,
                log_path=self.data_dir / "logs" / "llama-server.log",
                context=context_size(selection.model, self.ram_gb),
                threads=threads,
            )
            proc.start()
            self.chat = proc
            self.client = LlamaClient(proc.url)
            return self.client, "llama"

    def ask(self, body: dict) -> dict:
        mode = body.get("mode") or "chat"
        if mode not in {"chat", "summarize", "rewrite", "translate"}:
            raise ValueError(f"Unknown mode '{mode}'.")
        locale = body.get("locale") or self.settings.locale
        if locale not in {"en", "nl"}:
            locale = "en"
        tone = body.get("tone") if body.get("tone") in {"formal", "friendly", "shorter"} else "formal"
        direction = body.get("direction") if body.get("direction") in {"en-nl", "nl-en"} else "en-nl"
        grounded = bool(body.get("grounded", self.settings.grounded)) if mode == "chat" else False
        document_id = body.get("documentId") or None
        history = body.get("history") if isinstance(body.get("history"), list) else []
        text = str(body.get("text") or "").strip()

        with self._lock:
            doc: StoredDocument | None = None
            if mode == "summarize" and document_id:
                doc = self.library.get(str(document_id))
                if doc is None:
                    raise ValueError("That document is not in the library.")
                text = doc.text
            if not text:
                raise ValueError("There is no text to work with.")
            selection = self.selection()
            sources: list[Hit] = []
            if mode == "chat" and grounded:
                sources = pack_hits(self.library.search(text, k=4), selection.model.source_budget_chars)
            budget = selection.model.source_budget_chars

        try:
            client, kind = self.writer()
        except (LlamaError, ChecksumError) as exc:
            raise RuntimeError(str(exc)) from exc

        warning = None
        timings = None
        if client is None:
            answer, sources, engine_name, warning = self._without_model(
                mode, text, locale, sources, doc, kind
            )
        else:
            engine_name = "mock" if self.mock else "llama"
            if self.mock:
                warning = t(locale, "rehearsal")
            if mode == "summarize":
                answer, timings = self._summarize(client, text, locale, budget)
                if doc is not None:
                    sources = [_preview(doc, text)]
            else:
                messages = build_messages(
                    mode,
                    text,
                    locale,
                    sources if mode == "chat" else [],
                    tone=tone,
                    direction=direction,
                    history=history,
                )
                if mode == "chat":
                    temperature = 0.2 if sources else 0.7
                    max_tokens = 400
                elif mode == "rewrite":
                    temperature = 0.4
                    max_tokens = 500
                else:
                    temperature = 0.1
                    max_tokens = 600
                answer, timings = client.chat(messages, max_tokens=max_tokens, temperature=temperature)

        speed = None
        if timings and timings.get("predicted_per_second"):
            speed = round(float(timings["predicted_per_second"]), 1)
        return {
            "answer": answer,
            "engine": engine_name,
            "sources": [hit_dict(hit) for hit in sources],
            "modelId": None if engine_name == "excerpt" else selection.model.id,
            "warning": warning,
            "tokensPerSecond": speed,
        }

    def _without_model(self, mode, text, locale, sources, doc, kind):
        missing = t(locale, "engineMissing") if kind == "no-engine" else t(locale, "noModel")
        if mode == "chat" and sources:
            return _excerpt(sources, locale), sources, "excerpt", missing
        if mode == "chat":
            return t(locale, "noHit"), [], "excerpt", missing
        if mode == "summarize":
            preview = text[:900].strip()
            hits = [_preview(doc, preview)] if doc is not None else []
            return preview, hits, "excerpt", t(locale, "excerptBody")
        raise NoModelError(missing)

    def _summarize(self, client, text: str, locale: str, budget: int):
        parts = plan_summary(text, budget)
        if len(parts) <= 1:
            messages = build_messages("summarize", parts[0] if parts else text, locale, [])
            return client.chat(messages, max_tokens=400, temperature=0.2)
        partials = []
        timings: dict = {}
        for part in parts:
            messages = build_messages("summarize", part, locale, [])
            piece, timings = client.chat(messages, max_tokens=220, temperature=0.2)
            partials.append(piece)
        messages = build_messages("summarize", "\n\n".join(partials), locale, [])
        return client.chat(messages, max_tokens=400, temperature=0.2)


def _excerpt(sources: list[Hit], locale: str) -> str:
    lines = [t(locale, "excerptBody"), ""]
    for hit in sources:
        lines.append(f"[{hit.n}] {hit.chunk.doc_name}")
        lines.append(hit.chunk.text.strip())
        lines.append("")
    return "\n".join(lines).strip()


def _preview(doc: StoredDocument, text: str) -> Hit:
    snippet = text.strip()[:500]
    chunk = Chunk(
        id=f"{doc.id}:preview",
        doc_id=doc.id,
        doc_name=doc.name,
        index=0,
        text=snippet,
        start=0,
        end=len(snippet),
    )
    return Hit(n=1, score=1.0, chunk=chunk)
