import type { Chunk } from "./chunking";

export interface Hit {
  n: number;
  score: number;
  chunk: Chunk;
}

export function cosine(a: number[], b: number[]): number {
  if (a.length !== b.length || a.length === 0) return 0;
  let dot = 0;
  let na = 0;
  let nb = 0;
  for (let i = 0; i < a.length; i += 1) {
    dot += a[i] * b[i];
    na += a[i] * a[i];
    nb += b[i] * b[i];
  }
  if (na === 0 || nb === 0) return 0;
  return dot / Math.sqrt(na * nb);
}

export function retrieve(queryVec: number[], chunks: Chunk[], vectors: number[][], k = 4): Hit[] {
  const scored = chunks.map((chunk, index) => ({ score: cosine(queryVec, vectors[index]), chunk }));
  scored.sort((a, b) => b.score - a.score || a.chunk.docName.localeCompare(b.chunk.docName) || a.chunk.index - b.chunk.index);
  const hits: Hit[] = [];
  for (const item of scored) {
    if (item.score <= 0) break;
    hits.push({ n: hits.length + 1, score: item.score, chunk: item.chunk });
    if (hits.length >= k) break;
  }
  return hits;
}

export function packHits(hits: Hit[], budgetChars: number): Hit[] {
  const packed: Hit[] = [];
  let used = 0;
  for (const hit of hits) {
    if (hit.score <= 0) continue;
    if (packed.length && used + hit.chunk.text.length > budgetChars) break;
    packed.push(hit);
    used += hit.chunk.text.length;
  }
  return packed.map((hit, index) => ({ n: index + 1, score: hit.score, chunk: hit.chunk }));
}
