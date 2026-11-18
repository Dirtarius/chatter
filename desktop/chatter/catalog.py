from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from chatter.paths import catalog_dir


@dataclass(frozen=True)
class ModelSpec:
    id: str
    name: str
    family: str
    parameters: str
    quant: str
    repo: str
    base_model: str
    file: str
    sha256: str
    bytes: int
    license: str
    url: str
    min_ram_gb: float
    context_default: int
    source_budget_chars: int
    note: str = ""


@dataclass(frozen=True)
class EmbeddingSpec:
    id: str
    name: str
    repo: str
    base_model: str
    file: str
    sha256: str
    bytes: int
    license: str
    quant: str
    url: str
    note: str = ""


@dataclass(frozen=True)
class Catalog:
    models: dict[str, ModelSpec]
    embedding: EmbeddingSpec
    llama_cpp_release: str

    def model(self, model_id: str) -> ModelSpec:
        try:
            return self.models[model_id]
        except KeyError as exc:
            known = ", ".join(self.models)
            raise KeyError(f"Unknown model '{model_id}'. Known models: {known}.") from exc

    def ordered(self) -> list[ModelSpec]:
        order = ["qwen2.5-0.5b", "qwen2.5-1.5b", "qwen3-4b"]
        return [self.models[mid] for mid in order if mid in self.models]


def _model(raw: dict) -> ModelSpec:
    return ModelSpec(
        id=raw["id"],
        name=raw["name"],
        family=raw["family"],
        parameters=raw["parameters"],
        quant=raw["quant"],
        repo=raw["repo"],
        base_model=raw.get("baseModel", raw["repo"]),
        file=raw["file"],
        sha256=raw["sha256"].lower(),
        bytes=int(raw["bytes"]),
        license=raw["license"],
        url=raw["url"],
        min_ram_gb=float(raw["minRamGb"]),
        context_default=int(raw["contextDefault"]),
        source_budget_chars=int(raw["sourceBudgetChars"]),
        note=raw.get("note", ""),
    )


def load_catalog(path: Path | None = None) -> Catalog:
    path = path or (catalog_dir() / "models.json")
    raw = json.loads(path.read_text(encoding="utf-8"))
    models = {item["id"]: _model(item) for item in raw["models"]}
    emb = raw["embedding"]
    embedding = EmbeddingSpec(
        id=emb["id"],
        name=emb["name"],
        repo=emb["repo"],
        base_model=emb.get("baseModel", emb["repo"]),
        file=emb["file"],
        sha256=emb["sha256"].lower(),
        bytes=int(emb["bytes"]),
        license=emb["license"],
        quant=emb["quant"],
        url=emb["url"],
        note=emb.get("note", ""),
    )
    return Catalog(
        models=models,
        embedding=embedding,
        llama_cpp_release=raw.get("llamaCppRelease", ""),
    )


def load_engines(path: Path | None = None) -> dict:
    path = path or (catalog_dir() / "engines.json")
    return json.loads(path.read_text(encoding="utf-8"))
