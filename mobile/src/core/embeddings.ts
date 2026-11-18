import stopwords from "../../catalog/stopwords.json";

const OFFSET = 2166136261;
const PRIME = 16777619;
export const HASH_DIM = 256;

const STOP = new Set((stopwords as string[]).map((word) => word.toLowerCase()));

export function fnv1a(text: string): number {
  let hash = OFFSET >>> 0;
  const bytes = new TextEncoder().encode(text);
  for (const byte of bytes) {
    hash ^= byte;
    hash = Math.imul(hash, PRIME) >>> 0;
  }
  return hash >>> 0;
}

function isTokenChar(ch: string): boolean {
  if (/[0-9a-z]/.test(ch)) return true;
  const code = ch.charCodeAt(0);
  return code >= 0x00c0 && code <= 0x024f;
}

export function tokens(text: string): string[] {
  const words: string[] = [];
  let buf = "";
  for (const ch of text.toLowerCase()) {
    if (isTokenChar(ch)) buf += ch;
    else if (buf) {
      words.push(buf);
      buf = "";
    }
  }
  if (buf) words.push(buf);
  let content = words.filter((word) => !STOP.has(word) && word.length > 1);
  if (!content.length) content = words.filter((word) => word.length > 1);
  return content;
}

export function grams(text: string): string[] {
  const parts = tokens(text);
  const out = parts.slice();
  for (let i = 0; i < parts.length - 1; i += 1) out.push(`${parts[i]}_${parts[i + 1]}`);
  return out;
}

export class HashingEmbedder {
  readonly name = "hashing-v1";
  readonly dim = HASH_DIM;

  embed(text: string): number[] {
    const vec = new Array<number>(this.dim).fill(0);
    for (const gram of grams(text)) {
      const digest = fnv1a(gram);
      const bucket = digest % this.dim;
      const sign = Math.floor(digest / this.dim) % 2 === 0 ? 1 : -1;
      vec[bucket] += sign;
    }
    let norm = 0;
    for (const value of vec) norm += value * value;
    norm = Math.sqrt(norm);
    if (norm === 0) return vec;
    return vec.map((value) => value / norm);
  }
}
