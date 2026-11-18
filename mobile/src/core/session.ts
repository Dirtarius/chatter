import { chunkDocument, type Chunk } from "./chunking";
import { HashingEmbedder } from "./embeddings";
import { extractBytes } from "./extract";
import { t } from "./i18n";
import { packHits, retrieve, type Hit } from "./retrieve";

export interface StoredDocument {
  id: string;
  name: string;
  text: string;
  chars: number;
  added: string;
  truncated: boolean;
}

export interface AskRequest {
  mode: "chat" | "summarize" | "rewrite" | "translate";
  text: string;
  locale?: string;
  grounded?: boolean;
  documentId?: string | null;
}

export interface Source {
  n: number;
  docId: string;
  docName: string;
  text: string;
  score: number;
}

export interface AskResult {
  answer: string;
  engine: "excerpt";
  sources: Source[];
  warning: string | null;
}

export class NoModelError extends Error {}

export class Library {
  documents: StoredDocument[] = [];
  chunks: Chunk[] = [];
  private vectors = new Map<string, number[]>();
  private embedder = new HashingEmbedder();

  addText(name: string, text: string): StoredDocument {
    const clean = text.trim();
    if (!clean) throw new Error("There is no text to keep.");
    const safeName = name.split(/[\\/]/).pop()?.trim() || "note.md";
    const id = newId();
    const { chunks, truncated } = chunkDocument(id, safeName, clean);
    const doc: StoredDocument = {
      id,
      name: safeName,
      text: clean,
      chars: clean.length,
      added: new Date().toISOString().slice(0, 19) + "Z",
      truncated,
    };
    this.documents.push(doc);
    for (const chunk of chunks) {
      this.chunks.push(chunk);
      this.vectors.set(chunk.id, this.embedder.embed(chunk.text));
    }
    return doc;
  }

  addBytes(name: string, data: Uint8Array): StoredDocument {
    return this.addText(name, extractBytes(name, data));
  }

  delete(docId: string): boolean {
    const before = this.documents.length;
    this.documents = this.documents.filter((doc) => doc.id !== docId);
    if (this.documents.length === before) return false;
    for (const chunk of this.chunks) if (chunk.docId === docId) this.vectors.delete(chunk.id);
    this.chunks = this.chunks.filter((chunk) => chunk.docId !== docId);
    return true;
  }

  get(docId: string): StoredDocument | undefined {
    return this.documents.find((doc) => doc.id === docId);
  }

  search(query: string, k = 4): Hit[] {
    if (!this.chunks.length) return [];
    const vectors = this.chunks.map((chunk) => this.vectors.get(chunk.id) || new Array(this.embedder.dim).fill(0));
    return retrieve(this.embedder.embed(query), this.chunks, vectors, k);
  }

  toJSON(): unknown {
    return {
      embedder: this.embedder.name,
      documents: this.documents,
      chunks: this.chunks,
      vectors: Object.fromEntries([...this.vectors].map(([id, vec]) => [id, vec.map((value) => Math.round(value * 1e6) / 1e6)])),
    };
  }

  static fromJSON(raw: string): Library {
    const library = new Library();
    const parsed = JSON.parse(raw) as {
      documents?: StoredDocument[];
      chunks?: Chunk[];
    };
    library.documents = parsed.documents || [];
    library.chunks = parsed.chunks || [];
    for (const chunk of library.chunks) library.vectors.set(chunk.id, library.embedder.embed(chunk.text));
    return library;
  }
}

export function answerFromLibrary(library: Library, request: AskRequest, budgetChars = 1400): AskResult {
  const locale = request.locale === "nl" ? "nl" : "en";
  const mode = request.mode;
  let text = request.text.trim();
  let doc: StoredDocument | undefined;
  if (mode === "summarize" && request.documentId) {
    doc = library.get(request.documentId);
    if (!doc) throw new Error("That document is not in the library.");
    text = doc.text;
  }
  if (!text) throw new Error("There is no text to work with.");
  const grounded = request.grounded !== false;
  const hits = mode === "chat" && grounded ? packHits(library.search(text, 4), budgetChars) : [];
  if (mode === "rewrite" || mode === "translate") {
    throw new NoModelError(t(locale, "noModel"));
  }
  if (mode === "chat" && hits.length) {
    return {
      answer: excerpt(hits, locale),
      engine: "excerpt",
      sources: hits.map(sourceOf),
      warning: t(locale, "noModel"),
    };
  }
  if (mode === "chat") {
    return { answer: t(locale, "noHit"), engine: "excerpt", sources: [], warning: t(locale, "noModel") };
  }
  const preview = text.slice(0, 900).trim();
  return {
    answer: preview,
    engine: "excerpt",
    sources: doc ? [{ n: 1, docId: doc.id, docName: doc.name, text: preview.slice(0, 500), score: 1 }] : [],
    warning: t(locale, "excerptBody"),
  };
}

function excerpt(hits: Hit[], locale: string): string {
  const lines = [t(locale, "excerptBody"), ""];
  for (const hit of hits) {
    lines.push(`[${hit.n}] ${hit.chunk.docName}`, hit.chunk.text.trim(), "");
  }
  return lines.join("\n").trim();
}

function sourceOf(hit: Hit): Source {
  return {
    n: hit.n,
    docId: hit.chunk.docId,
    docName: hit.chunk.docName,
    text: hit.chunk.text,
    score: Math.round(hit.score * 10000) / 10000,
  };
}

function newId(): string {
  const bytes = new Uint8Array(6);
  crypto.getRandomValues(bytes);
  return "doc_" + [...bytes].map((byte) => byte.toString(16).padStart(2, "0")).join("");
}
