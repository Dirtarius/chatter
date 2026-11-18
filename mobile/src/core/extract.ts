import { strFromU8, unzipSync, decompressSync } from "fflate";

const TEXT = new Set([".txt", ".md", ".markdown", ".text"]);

export class UnsupportedFile extends Error {}
export class EmptyDocument extends Error {}

export function extractBytes(name: string, data: Uint8Array): string {
  const dot = name.lastIndexOf(".");
  const suffix = dot === -1 ? "" : name.slice(dot).toLowerCase();
  if (!TEXT.has(suffix) && suffix !== ".pdf" && suffix !== ".docx") {
    throw new UnsupportedFile(suffix || name);
  }
  let text = "";
  if (TEXT.has(suffix)) text = new TextDecoder("utf-8", { fatal: false }).decode(data);
  else if (suffix === ".docx") text = extractDocx(data);
  else text = extractPdf(data);
  text = text.replace(/\0/g, "").trim();
  if (!text) throw new EmptyDocument(name);
  return text;
}

export function extractDocx(data: Uint8Array): string {
  let files: Record<string, Uint8Array>;
  try {
    files = unzipSync(data);
  } catch {
    throw new EmptyDocument("docx");
  }
  const xmlBytes = files["word/document.xml"];
  if (!xmlBytes) throw new EmptyDocument("docx");
  const xml = strFromU8(xmlBytes);
  const lines: string[] = [];
  for (const block of xml.split(/<\/w:p>/)) {
    const parts = [...block.matchAll(/<w:t[^>]*>([\s\S]*?)<\/w:t>/g)].map((match) => decodeXml(match[1]));
    const line = parts.join("").trim();
    if (line) lines.push(line);
  }
  return lines.join("\n");
}

function decodeXml(value: string): string {
  return value
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"')
    .replace(/&apos;/g, "'")
    .replace(/&amp;/g, "&");
}

export function extractPdf(data: Uint8Array): string {
  const pieces: string[] = [];
  const source = data;
  let from = 0;
  while (from < source.length) {
    const start = indexOfAscii(source, "stream", from);
    if (start === -1) break;
    let dataStart = start + "stream".length;
    if (source[dataStart] === 13 && source[dataStart + 1] === 10) dataStart += 2;
    else if (source[dataStart] === 10) dataStart += 1;
    const end = indexOfAscii(source, "endstream", dataStart);
    if (end === -1) break;
    let raw = source.slice(dataStart, end);
    const windowStart = Math.max(0, start - 240);
    const window = ascii(source.slice(windowStart, start));
    if (window.includes("FlateDecode")) {
      const inflated = inflate(raw);
      if (!inflated) {
        from = end + "endstream".length;
        continue;
      }
      raw = new Uint8Array(inflated);
    }
    const text = pdfStrings(raw);
    if (text) pieces.push(text);
    from = end + "endstream".length;
  }
  return pieces.join("\n").trim();
}

function inflate(raw: Uint8Array): Uint8Array | null {
  const candidates = [raw, stripNewline(raw)];
  for (const candidate of candidates) {
    try {
      return decompressSync(candidate);
    } catch {
      continue;
    }
  }
  return null;
}

function stripNewline(raw: Uint8Array): Uint8Array {
  let end = raw.length;
  if (end >= 2 && raw[end - 2] === 13 && raw[end - 1] === 10) end -= 2;
  else if (end >= 1 && (raw[end - 1] === 10 || raw[end - 1] === 13)) end -= 1;
  return raw.slice(0, end);
}

function pdfStrings(raw: Uint8Array): string {
  const found: string[] = [];
  let i = 0;
  while (i < raw.length) {
    if (raw[i] === 0x28) {
      const [text, next] = readLiteral(raw, i);
      if (text) found.push(text);
      i = next;
      continue;
    }
    if (raw[i] === 0x3c && raw[i + 1] !== 0x3c) {
      const [text, next] = readHex(raw, i);
      if (text) found.push(text);
      i = next;
      continue;
    }
    i += 1;
  }
  return found.join(" ");
}

function readLiteral(data: Uint8Array, i: number): [string, number] {
  i += 1;
  const out: number[] = [];
  let depth = 1;
  while (i < data.length && depth) {
    const current = data[i];
    if (current === 0x5c) {
      i += 1;
      if (i >= data.length) break;
      const esc = data[i];
      const mapped: Record<number, number> = { 110: 10, 114: 13, 116: 9, 98: 8, 102: 12, 40: 40, 41: 41, 92: 92 };
      if (mapped[esc] != null) out.push(mapped[esc]);
      else if (esc >= 48 && esc <= 55) {
        const octal = [esc];
        for (let k = 0; k < 2; k += 1) {
          if (i + 1 < data.length && data[i + 1] >= 48 && data[i + 1] <= 55) {
            i += 1;
            octal.push(data[i]);
          }
        }
        out.push(parseInt(String.fromCharCode(...octal), 8) & 0xff);
      } else if (esc !== 10 && esc !== 13) out.push(esc);
    } else if (current === 0x28) {
      depth += 1;
      out.push(current);
    } else if (current === 0x29) {
      depth -= 1;
      if (depth) out.push(current);
    } else out.push(current);
    i += 1;
  }
  return [decodePdfText(Uint8Array.from(out)), i];
}

function readHex(data: Uint8Array, i: number): [string, number] {
  i += 1;
  const hex: number[] = [];
  while (i < data.length && data[i] !== 0x3e) {
    if (data[i] !== 32 && data[i] !== 10 && data[i] !== 13 && data[i] !== 9) hex.push(data[i]);
    i += 1;
  }
  if (i < data.length && data[i] === 0x3e) i += 1;
  if (hex.length % 2 === 1) hex.push(48);
  const raw = new Uint8Array(hex.length / 2);
  for (let k = 0; k < raw.length; k += 1) {
    const byte = Number.parseInt(String.fromCharCode(hex[k * 2], hex[k * 2 + 1]), 16);
    if (Number.isNaN(byte)) return ["", i];
    raw[k] = byte;
  }
  return [decodePdfText(raw), i];
}

function decodePdfText(raw: Uint8Array): string {
  let text = "";
  if (raw.length >= 2 && raw[0] === 0xfe && raw[1] === 0xff) {
    const chars: string[] = [];
    for (let i = 2; i + 1 < raw.length; i += 2) chars.push(String.fromCharCode((raw[i] << 8) | raw[i + 1]));
    text = chars.join("");
  } else {
    text = new TextDecoder("utf-8", { fatal: false }).decode(raw);
  }
  if (!text) return "";
  const printable = [...text].filter((ch) => /[\p{L}\p{N}\p{P}\p{Z}\s]/u.test(ch)).length;
  if (printable / text.length < 0.75) return "";
  return text.split(/\s+/).filter(Boolean).join(" ");
}

function indexOfAscii(data: Uint8Array, needle: string, from: number): number {
  const bytes = new TextEncoder().encode(needle);
  outer: for (let i = from; i <= data.length - bytes.length; i += 1) {
    for (let j = 0; j < bytes.length; j += 1) if (data[i + j] !== bytes[j]) continue outer;
    return i;
  }
  return -1;
}

function ascii(data: Uint8Array): string {
  return new TextDecoder("latin1").decode(data);
}
