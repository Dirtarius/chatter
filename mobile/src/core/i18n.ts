import table from "../../catalog/strings.json";

type Bundle = Record<string, string>;
const STRINGS = table as { en: Bundle; nl: Bundle };

export type Locale = "en" | "nl";

export function t(locale: string, key: string, vars?: Record<string, string | number>): string {
  const bundle = locale === "nl" ? STRINGS.nl : STRINGS.en;
  let raw = bundle[key] || STRINGS.en[key] || key;
  if (vars) {
    for (const [name, value] of Object.entries(vars)) raw = raw.split(`{${name}}`).join(String(value));
  }
  return raw;
}

export function localesMatch(): boolean {
  const en = Object.keys(STRINGS.en).sort();
  const nl = Object.keys(STRINGS.nl).sort();
  return en.join("|") === nl.join("|");
}
