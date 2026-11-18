from __future__ import annotations

import io
import re
import zipfile
import zlib
from pathlib import Path
from xml.etree import ElementTree as ET

TEXT_SUFFIXES = {".txt", ".md", ".markdown", ".text"}
SUPPORTED = TEXT_SUFFIXES | {".pdf", ".docx"}

_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_STREAM = re.compile(br"stream\r?\n(.*?)endstream", re.DOTALL)


class UnsupportedFile(ValueError):
    pass


class EmptyDocument(ValueError):
    pass


def extract_path(path: Path) -> str:
    return extract_bytes(path.name, path.read_bytes())


def extract_bytes(name: str, data: bytes) -> str:
    suffix = Path(name).suffix.lower()
    if suffix not in SUPPORTED:
        raise UnsupportedFile(suffix or name)
    if suffix in TEXT_SUFFIXES:
        text = data.decode("utf-8", errors="replace")
    elif suffix == ".docx":
        text = extract_docx(data)
    else:
        text = extract_pdf(data)
    text = text.replace("\x00", "").strip()
    if not text:
        raise EmptyDocument(name)
    return text


def extract_docx(data: bytes) -> str:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise EmptyDocument("docx") from exc
    try:
        xml = archive.read("word/document.xml")
    except KeyError as exc:
        raise EmptyDocument("docx") from exc
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as exc:
        raise EmptyDocument("docx") from exc
    paragraphs: list[str] = []
    for paragraph in root.iter(f"{{{_W_NS}}}p"):
        parts = [node.text or "" for node in paragraph.iter(f"{{{_W_NS}}}t")]
        line = "".join(parts).strip()
        if line:
            paragraphs.append(line)
    return "\n".join(paragraphs)


def extract_pdf(data: bytes) -> str:
    """Pull visible strings out of simple PDFs.

    Handles literal strings and FlateDecode streams. It does not apply
    ToUnicode CMaps, so a PDF that stores text as custom glyph ids will
    come back thin or empty. Callers should say so instead of pretending
    the page was read.
    """
    pieces: list[str] = []
    for match in _STREAM.finditer(data):
        raw = match.group(1)
        window = data[max(0, match.start() - 240) : match.start()]
        if b"FlateDecode" in window:
            inflated = _inflate(raw)
            if inflated is None:
                continue
            raw = inflated
        text = _pdf_strings(raw)
        if text:
            pieces.append(text)
    return "\n".join(pieces).strip()


def _inflate(raw: bytes) -> bytes | None:
    candidates = [raw, raw.strip(b"\r\n")]
    if raw.endswith(b"\n"):
        candidates.append(raw[:-1])
    if raw.endswith(b"\r\n"):
        candidates.append(raw[:-2])
    for candidate in candidates:
        try:
            return zlib.decompress(candidate)
        except zlib.error:
            continue
    return None


def _pdf_strings(raw: bytes) -> str:
    found: list[str] = []
    i = 0
    n = len(raw)
    while i < n:
        current = raw[i]
        if current == 0x28:  # (
            text, i = _read_literal(raw, i)
            if text:
                found.append(text)
            continue
        if current == 0x3C and i + 1 < n and raw[i + 1] != 0x3C:  # <hex>
            text, i = _read_hex(raw, i)
            if text:
                found.append(text)
            continue
        i += 1
    return " ".join(found)


def _read_literal(data: bytes, i: int) -> tuple[str, int]:
    i += 1
    out = bytearray()
    depth = 1
    while i < len(data) and depth:
        current = data[i]
        if current == 0x5C:  # backslash
            i += 1
            if i >= len(data):
                break
            esc = data[i]
            mapped = {
                ord("n"): 10,
                ord("r"): 13,
                ord("t"): 9,
                ord("b"): 8,
                ord("f"): 12,
                ord("("): 40,
                ord(")"): 41,
                ord("\\"): 92,
            }.get(esc)
            if mapped is not None:
                out.append(mapped)
            elif 48 <= esc <= 55:
                octal = bytearray((esc,))
                for _ in range(2):
                    if i + 1 < len(data) and 48 <= data[i + 1] <= 55:
                        i += 1
                        octal.append(data[i])
                    else:
                        break
                out.append(int(octal, 8) & 0xFF)
            elif esc not in (10, 13):
                out.append(esc)
        elif current == 0x28:
            depth += 1
            out.append(current)
        elif current == 0x29:
            depth -= 1
            if depth:
                out.append(current)
        else:
            out.append(current)
        i += 1
    return _decode_pdf_text(bytes(out)), i


def _read_hex(data: bytes, i: int) -> tuple[str, int]:
    i += 1
    hex_bytes = bytearray()
    while i < len(data) and data[i] != 0x3E:
        if data[i] not in (32, 10, 13, 9):
            hex_bytes.append(data[i])
        i += 1
    if i < len(data) and data[i] == 0x3E:
        i += 1
    if len(hex_bytes) % 2 == 1:
        hex_bytes.append(ord("0"))
    try:
        raw = bytes.fromhex(hex_bytes.decode("ascii"))
    except ValueError:
        return "", i
    return _decode_pdf_text(raw), i


def _decode_pdf_text(raw: bytes) -> str:
    if raw.startswith(b"\xfe\xff") and len(raw) >= 2:
        text = raw.decode("utf-16-be", errors="ignore")
    else:
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode("latin-1", errors="ignore")
    if not text:
        return ""
    printable = sum(ch.isprintable() or ch.isspace() for ch in text)
    if printable / len(text) < 0.75:
        return ""
    return " ".join(text.split())
