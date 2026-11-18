import catalog from "../../catalog/models.json";

export interface ModelSpec {
  id: string;
  name: string;
  family: string;
  parameters: string;
  quant: string;
  repo: string;
  baseModel: string;
  file: string;
  sha256: string;
  bytes: number;
  license: string;
  url: string;
  minRamGb: number;
  contextDefault: number;
  sourceBudgetChars: number;
  note?: string;
}

export interface EmbeddingSpec {
  id: string;
  name: string;
  repo: string;
  baseModel: string;
  file: string;
  sha256: string;
  bytes: number;
  license: string;
  quant: string;
  url: string;
  note?: string;
}

export interface Catalog {
  models: Record<string, ModelSpec>;
  ordered: ModelSpec[];
  embedding: EmbeddingSpec;
}

export function loadCatalog(): Catalog {
  const ordered = catalog.models as ModelSpec[];
  const models: Record<string, ModelSpec> = {};
  for (const model of ordered) models[model.id] = model;
  return {
    models,
    ordered,
    embedding: catalog.embedding as EmbeddingSpec,
  };
}

export function contextSize(model: ModelSpec, ramGb: number | null): number {
  if (model.id === "qwen3-4b" && ramGb != null && ramGb >= 12) return 4096;
  return model.contextDefault;
}
