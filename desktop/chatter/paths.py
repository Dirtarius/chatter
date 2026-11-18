from __future__ import annotations

import os
from pathlib import Path


def repo_root() -> Path:
    # desktop/chatter/paths.py -> repository root
    return Path(__file__).resolve().parents[2]


def catalog_dir() -> Path:
    override = os.environ.get("CHATTER_CATALOG")
    if override:
        return Path(override)
    return repo_root() / "catalog"


def default_data_dir() -> Path:
    override = os.environ.get("CHATTER_DATA")
    if override:
        return Path(override)
    xdg = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg) if xdg else Path.home() / ".local" / "share"
    return base / "chatter"


def examples_dir() -> Path:
    return repo_root() / "examples"
