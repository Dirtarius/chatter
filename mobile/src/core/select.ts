import { type Catalog, type ModelSpec, loadCatalog } from "./models";

export interface Selection {
  model: ModelSpec;
  reason: string;
  warning: string | null;
  automatic: boolean;
}

export function selectModel(catalog: Catalog, ramGb: number | null, override?: string | null): Selection {
  let model: ModelSpec;
  let reason: string;
  let automatic: boolean;
  if (override) {
    const found = catalog.models[override];
    if (!found) {
      throw new Error(`Unknown model '${override}'. Known models: ${Object.keys(catalog.models).join(", ")}.`);
    }
    model = found;
    reason = "Chosen by you.";
    automatic = false;
  } else if (ramGb == null) {
    model = catalog.models["qwen2.5-1.5b"];
    reason = "RAM could not be read, so Chatter uses the middle model.";
    automatic = true;
  } else if (ramGb < 4) {
    model = catalog.models["qwen2.5-0.5b"];
    reason = "Under 4 GB. The 0.5B model is the one that leaves room for the system.";
    automatic = true;
  } else if (ramGb < 8) {
    model = catalog.models["qwen2.5-1.5b"];
    reason = ramGb < 6
      ? "Between 4 and 6 GB. The 1.5B model is the best fit if the context stays short. The 0.5B model is the safer override."
      : "Between 6 and 8 GB. The 1.5B model is the comfortable choice.";
    automatic = true;
  } else {
    model = catalog.models["qwen3-4b"];
    reason = "8 GB or more. The 4B instruct model is the best one in this catalog that still fits on a phone.";
    automatic = true;
  }
  const warning = ramGb != null && ramGb < model.minRamGb
    ? `This model is comfortable from about ${model.minRamGb} GB. This device reports ${ramGb} GB, so the system may close the app.`
    : null;
  return { model, reason, warning, automatic };
}

export function recommended(ramGb: number | null): Selection {
  return selectModel(loadCatalog(), ramGb, null);
}
