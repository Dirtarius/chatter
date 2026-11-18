from __future__ import annotations

import os
import platform
import shutil
import tarfile
import zipfile
from pathlib import Path

from chatter.catalog import load_engines
from chatter.download import download_file


class UnsupportedPlatform(RuntimeError):
    pass


def platform_key(system: str | None = None, machine: str | None = None) -> str:
    system_name = (system if system is not None else platform.system()).lower()
    machine_name = (machine if machine is not None else platform.machine()).lower()
    if machine_name in {"x86_64", "amd64"}:
        arch = "x64"
    elif machine_name in {"arm64", "aarch64"}:
        arch = "arm64"
    else:
        raise UnsupportedPlatform(f"No Chatter engine build for CPU '{machine_name}'.")
    if system_name == "linux":
        family = "ubuntu"
    elif system_name == "darwin":
        family = "macos"
    elif system_name == "windows":
        family = "win"
    else:
        raise UnsupportedPlatform(f"No Chatter engine build for '{system_name}'.")
    return f"{family}-{arch}"


def engine_asset(system: str | None = None, machine: str | None = None) -> tuple[str, dict]:
    key = platform_key(system, machine)
    engines = load_engines()
    try:
        asset = engines["assets"][key]
    except KeyError as exc:
        raise UnsupportedPlatform(f"No pinned engine for {key}.") from exc
    sha = asset.get("sha256") or ""
    if len(sha) != 64:
        raise UnsupportedPlatform(f"The engine for {key} has no pinned checksum. Refusing to install it.")
    return key, asset


def find_server_binary(root: Path) -> Path | None:
    names = {"llama-server", "llama-server.exe"}
    for path in root.rglob("*"):
        if path.name in names and path.is_file():
            return path
    return None


def installed_binary(data_dir: Path) -> Path | None:
    pointer = data_dir / "bin" / "llama-server.path"
    if not pointer.is_file():
        return None
    path = Path(pointer.read_text(encoding="utf-8").strip())
    if path.is_file():
        return path
    return None


def install_engine(data_dir: Path, progress=None) -> Path:
    _key, asset = engine_asset()
    archive = data_dir / "bin" / asset["file"]
    download_file(asset["url"], archive, asset["sha256"], progress=progress)
    extract_dir = data_dir / "bin" / "llama.cpp"
    if extract_dir.exists():
        shutil.rmtree(extract_dir)
    extract_dir.mkdir(parents=True)
    if archive.suffix == ".zip":
        _safe_unzip(archive, extract_dir)
    else:
        with tarfile.open(archive) as bundle:
            bundle.extractall(extract_dir, filter="data")
    binary = find_server_binary(extract_dir)
    if binary is None:
        raise RuntimeError("The engine archive did not contain llama-server.")
    if os.name != "nt":
        binary.chmod(binary.stat().st_mode | 0o111)
    pointer = data_dir / "bin" / "llama-server.path"
    pointer.write_text(str(binary), encoding="utf-8")
    return binary


def _safe_unzip(archive: Path, dest: Path) -> None:
    dest_resolved = dest.resolve()
    with zipfile.ZipFile(archive) as bundle:
        for info in bundle.infolist():
            target = (dest / info.filename).resolve()
            if os.path.commonpath([dest_resolved, target]) != str(dest_resolved):
                raise RuntimeError(f"Unsafe path in engine archive: {info.filename}")
        bundle.extractall(dest)
