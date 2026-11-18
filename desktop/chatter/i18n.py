from __future__ import annotations

import json

from chatter.paths import catalog_dir

_CACHE: dict | None = None


def strings() -> dict:
    global _CACHE
    if _CACHE is None:
        _CACHE = json.loads((catalog_dir() / "strings.json").read_text(encoding="utf-8"))
    return _CACHE


def t(locale: str, key: str, **vars: object) -> str:
    table = strings()
    bundle = table.get(locale) or table["en"]
    raw = bundle.get(key) or table["en"].get(key) or key
    for name, value in vars.items():
        raw = raw.replace("{" + name + "}", str(value))
    return raw
