export interface Chunk {
  id: string;
  docId: string;
  docName: string;
  index: number;
  text: string;
  start: number;
  end: number;
}

export function normalize(text: string): string {
  return text.replace(/\r\n/g, "\n").replace(/\r/g, "\n").trim();
}

export function chunkText(text: string, size = 900, overlap = 140): Array<[string, number, number]> {
  if (size < 50) throw new Error("chunk size must be at least 50 characters");
  if (overlap < 0 || overlap >= size) throw new Error("overlap must be zero or smaller than the chunk size");
  text = normalize(text);
  if (!text) return [];
  if (text.length <= size) return [[text, 0, text.length]];

  const chunks: Array<[string, number, number]> = [];
  let start = 0;
  const n = text.length;
  while (start < n) {
    let end = Math.min(n, start + size);
    if (end < n) {
      const windowFrom = start + Math.floor(size / 2);
      const window = text.slice(windowFrom, end);
      const snapRel = Math.max(window.lastIndexOf(" "), window.lastIndexOf("\n"));
      if (snapRel !== -1) end = windowFrom + snapRel;
    }
    if (end <= start) end = Math.min(n, start + size);

    let pieceStart = start;
    while (pieceStart < end && /\s/.test(text[pieceStart])) pieceStart += 1;
    let pieceEnd = end;
    while (pieceEnd > pieceStart && /\s/.test(text[pieceEnd - 1])) pieceEnd -= 1;
    if (pieceEnd > pieceStart) chunks.push([text.slice(pieceStart, pieceEnd), pieceStart, pieceEnd]);

    if (end >= n) break;
    let next = overlap === 0 ? end : Math.max(start + 1, end - overlap);
    if (overlap !== 0 && next < n && !/\s/.test(text[next])) {
      const window = text.slice(start, next);
      const back = Math.max(window.lastIndexOf(" "), window.lastIndexOf("\n"));
      if (back !== -1 && start + back + 1 > start) next = start + back + 1;
    }
    if (next <= start) next = end > start ? end : start + 1;
    start = next;
  }
  return chunks;
}

export function chunkDocument(
  docId: string,
  docName: string,
  text: string,
  size = 900,
  overlap = 140,
  limit = 400,
): { chunks: Chunk[]; truncated: boolean } {
  const pieces = chunkText(text, size, overlap);
  const truncated = pieces.length > limit;
  const chunks: Chunk[] = pieces.slice(0, limit).map(([piece, start, end], index) => ({
    id: `${docId}:${index}`,
    docId,
    docName,
    index,
    text: piece,
    start,
    end,
  }));
  return { chunks, truncated };
}

export function planSummary(text: string, budget: number): string[] {
  text = normalize(text);
  if (!text) return [];
  if (text.length <= budget) return [text];
  return chunkText(text, budget, 0).map(([piece]) => piece).slice(0, 6);
}
