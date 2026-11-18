import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { zlibSync, zipSync, strToU8 } from "fflate";
import { chunkDocument, chunkText, normalize, planSummary } from "./chunking";
import { fnv1a, HashingEmbedder } from "./embeddings";
import { extractBytes } from "./extract";
import { localesMatch, t } from "./i18n";
import { loadCatalog, contextSize } from "./models";
import { buildMessages, stripThink, trimHistory } from "./prompts";
import { cosine, packHits, retrieve } from "./retrieve";
import { selectModel } from "./select";
import { answerFromLibrary, Library, NoModelError } from "./session";
import { sha256Hex, Sha256Hasher } from "./sha256";

const root = new URL("../../../", import.meta.url);
const hague = readFileSync(new URL("examples/the-hague.md", root), "utf8");
const canals = readFileSync(new URL("examples/amsterdam-canals.md", root), "utf8");

test("model bands match the phone policy", () => {
  const catalog = loadCatalog();
  assert.equal(selectModel(catalog, 3.9).model.id, "qwen2.5-0.5b");
  assert.equal(selectModel(catalog, 4).model.id, "qwen2.5-1.5b");
  assert.equal(selectModel(catalog, 6).model.id, "qwen2.5-1.5b");
  assert.equal(selectModel(catalog, 8).model.id, "qwen3-4b");
  assert.equal(selectModel(catalog, null).model.id, "qwen2.5-1.5b");
  const over = selectModel(catalog, 4, "qwen3-4b");
  assert.equal(over.model.id, "qwen3-4b");
  assert.ok(over.warning);
  assert.throws(() => selectModel(catalog, 8, "nope"));
  assert.equal(contextSize(catalog.models["qwen3-4b"], 8), 2048);
  assert.equal(contextSize(catalog.models["qwen3-4b"], 12), 4096);
  for (const model of catalog.ordered) {
    assert.equal(model.license, "Apache-2.0");
    assert.equal(model.sha256.length, 64);
  }
});

test("chunks overlap and stay inside their bounds", () => {
  const text = normalize(Array.from({ length: 400 }, (_, i) => `word${i}`).join(" "));
  const parts = chunkText(text, 220, 50);
  assert.ok(parts.length >= 3);
  for (const [piece, start, end] of parts) {
    assert.equal(piece, text.slice(start, end));
    assert.ok(piece.length <= 220);
  }
  for (let i = 1; i < parts.length; i += 1) assert.ok(parts[i][1] < parts[i - 1][2]);
  const planned = planSummary(`${"sentence. ".repeat(2000)}`, 500);
  assert.ok(planned.length > 1 && planned.length <= 6);
});

test("the government page outranks the canals", () => {
  const embedder = new HashingEmbedder();
  assert.equal(fnv1a("hague"), 767788609);
  const hagueChunks = chunkDocument("doc_hague", "the-hague.md", hague).chunks;
  const canalChunks = chunkDocument("doc_canals", "amsterdam-canals.md", canals).chunks;
  const chunks = [...hagueChunks, ...canalChunks];
  const vectors = chunks.map((chunk) => embedder.embed(chunk.text));
  const query = embedder.embed("Where does the Dutch government sit?");
  const hits = retrieve(query, chunks, vectors, 2);
  assert.equal(hits[0].chunk.docName, "the-hague.md");
  assert.ok(hits[0].score > cosine(query, embedder.embed(canalChunks[0].text)));
  const dutch = retrieve(embedder.embed("Waar zit de Nederlandse regering?"), chunks, vectors, 1);
  assert.equal(dutch[0].chunk.docName, "the-hague.md");
  const packed = packHits(hits, 10);
  assert.equal(packed.length, 1);
  assert.equal(packed[0].n, 1);
});

test("pdf, docx, and plain text extract", () => {
  assert.ok(extractBytes("note.md", new TextEncoder().encode(hague)).includes("The Hague"));
  const xml = `<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>The Hague</w:t></w:r></w:p><w:p><w:r><w:t>Den Haag</w:t></w:r></w:p></w:body></w:document>`;
  const docx = zipSync({ "word/document.xml": strToU8(xml) });
  assert.ok(extractBytes("seat.docx", docx).includes("Den Haag"));
  const sentence = "The Dutch government sits in The Hague.";
  assert.ok(extractBytes("seat.pdf", pdf(sentence, false)).includes("The Hague"));
  assert.ok(extractBytes("seat.pdf", pdf(sentence, true)).includes("The Hague"));
  assert.throws(() => extractBytes("photo.png", new Uint8Array([1, 2, 3])));
});

test("prompts stay on the source and both languages exist", () => {
  const chunks = chunkDocument("doc_hague", "the-hague.md", hague).chunks;
  const messages = buildMessages({
    mode: "chat",
    text: "Where does the Dutch government sit?",
    locale: "en",
    sources: [{ n: 1, score: 0.9, chunk: chunks[0] }],
  });
  assert.match(messages[0].content, /only the numbered sources/);
  assert.match(messages[0].content, /The Hague/);
  const dutch = buildMessages({ mode: "translate", text: "Good morning", locale: "nl", direction: "en-nl" });
  assert.match(dutch[0].content, /Nederlands/);
  assert.equal(stripThink("<think>secret</think>\nThe Hague."), "The Hague.");
  const kept = trimHistory([
    { role: "user", content: "a".repeat(100) },
    { role: "assistant", content: "b".repeat(100) },
    { role: "user", content: "newest" },
  ], 120);
  assert.equal(kept[kept.length - 1].content, "newest");
  assert.ok(localesMatch());
  assert.equal(t("nl", "added", { name: "notes.md" }).includes("notes.md"), true);
});

test("excerpt answers cite The Hague and refuse a rewrite", () => {
  const library = new Library();
  library.addText("the-hague.md", hague);
  library.addText("amsterdam-canals.md", canals);
  const result = answerFromLibrary(library, { mode: "chat", text: "Where does the Dutch government sit?", locale: "en" });
  assert.equal(result.engine, "excerpt");
  assert.match(result.answer, /The Hague/);
  assert.equal(result.sources[0].docName, "the-hague.md");
  assert.equal(result.sources[0].text.includes("Rijksmuseum"), false);
  assert.throws(() => answerFromLibrary(library, { mode: "rewrite", text: "See you tomorrow." }), NoModelError);
  const restored = Library.fromJSON(JSON.stringify(library.toJSON()));
  const again = answerFromLibrary(restored, { mode: "chat", text: "Where does the Dutch government sit?" });
  assert.equal(again.sources[0].docName, "the-hague.md");
});

test("sha256 matches the empty vector and survives a split", () => {
  assert.equal(sha256Hex(new Uint8Array()), "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855");
  const bytes = new TextEncoder().encode("hello chatter");
  const whole = sha256Hex(bytes);
  const hasher = new Sha256Hasher();
  hasher.update(bytes.subarray(0, 3));
  hasher.update(bytes.subarray(3));
  assert.equal(hasher.hex(), whole);
  assert.equal(whole, createHash("sha256").update(bytes).digest("hex"));
  const longer = new Uint8Array(200);
  for (let i = 0; i < longer.length; i += 1) longer[i] = i;
  assert.equal(sha256Hex(longer), createHash("sha256").update(longer).digest("hex"));
});

function pdf(text: string, flate: boolean): Uint8Array {
  let stream = new TextEncoder().encode(`BT (${text}) Tj ET`);
  let extra = "";
  if (flate) {
    stream = zlibSync(stream);
    extra = "/Filter /FlateDecode ";
  }
  const header = `1 0 obj << /Length ${stream.length} ${extra}>>\nstream\n`;
  const prefix = new TextEncoder().encode(`%PDF-1.4\n${header}`);
  const suffix = new TextEncoder().encode("\nendstream\nendobj\n%%EOF\n");
  const out = new Uint8Array(prefix.length + stream.length + suffix.length);
  out.set(prefix, 0);
  out.set(stream, prefix.length);
  out.set(suffix, prefix.length + stream.length);
  return out;
}
