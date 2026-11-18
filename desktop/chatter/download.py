from __future__ import annotations

import hashlib
import urllib.request
from pathlib import Path
from typing import Callable

Progress = Callable[[int, int], None]

_UA = "Chatter/0.1 (offline assistant; checksum-verified download)"


class ChecksumError(RuntimeError):
    def __init__(self, expected: str, actual: str):
        super().__init__(
            f"Checksum mismatch. Expected {expected}, got {actual}. The file was discarded."
        )
        self.expected = expected
        self.actual = actual


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            block = handle.read(1024 * 1024)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def download_file(
    url: str,
    dest: Path,
    expected_sha256: str,
    progress: Progress | None = None,
    timeout: int = 60,
) -> Path:
    """Stream a file to disk and keep it only when the SHA-256 matches.

    A file that is already present and already matches is left alone.
    """
    expected = expected_sha256.lower()
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_file() and sha256_file(dest) == expected:
        size = dest.stat().st_size
        if progress:
            progress(size, size)
        return dest

    partial = dest.with_name(dest.name + ".part")
    if partial.exists():
        partial.unlink()
    digest = hashlib.sha256()
    request = urllib.request.Request(
        url,
        headers={"User-Agent": _UA, "Accept-Encoding": "identity"},
    )
    done = 0
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response, partial.open("wb") as handle:
            total = int(response.headers.get("Content-Length") or 0)
            while True:
                block = response.read(256 * 1024)
                if not block:
                    break
                handle.write(block)
                digest.update(block)
                done += len(block)
                if progress:
                    progress(done, total)
    except Exception:
        partial.unlink(missing_ok=True)
        raise

    actual = digest.hexdigest()
    if actual != expected:
        partial.unlink(missing_ok=True)
        raise ChecksumError(expected, actual)
    partial.replace(dest)
    return dest
