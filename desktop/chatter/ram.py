from __future__ import annotations

import os


def total_ram_gb() -> float | None:
    """Total physical RAM, not free RAM. Phones report the same kind of number."""
    try:
        pages = os.sysconf("SC_PHYS_PAGES")
        page_size = os.sysconf("SC_PAGE_SIZE")
    except (AttributeError, OSError, ValueError):
        return None
    if not pages or not page_size:
        return None
    return (pages * page_size) / (1024 ** 3)
