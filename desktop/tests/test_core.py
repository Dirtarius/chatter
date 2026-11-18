from __future__ import annotations

import hashlib
import io
import json
import threading
import unittest
import zipfile
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from chatter.catalog import load_catalog, load_engines
from chatter.chunking import chunk_document, chunk_text, normalize, plan_summary
from chatter.download import ChecksumError, download_file
from chatter.embeddings import HashingEmbedder, fnv1a
from chatter.engine import platform_key
from chatter.extract import EmptyDocument, UnsupportedFile, extract_bytes
from chatter.i18n import strings, t
from chatter.prompts import build_messages, strip_think, trim_history
from chatter.retrieve import cosine, pack_hits, retrieve
from chatter.select import context_size, select_model


ROOT = Path(__file__).resolve().parents[2]
HAGUE = (ROOT / "examples" / "the-hague.md").read_text(encoding="utf-8")
CANALS = (ROOT / "examples" / "amsterdam-canals.md").read_text(encoding="utf-8")


class SelectTests(unittest.TestCase):
    def setUp(self):
        self.catalog = load_catalog()

    def test_ram_bands(self):
        self.assertEqual(select_model(self.catalog, 2).model.id, "qwen2.5-0.5b")
        self.assertEqual(select_model(self.catalog, 3.9).model.id, "qwen2.5-0.5b")
        self.assertEqual(select_model(self.catalog, 4).model.id, "qwen2.5-1.5b")
        self.assertEqual(select_model(self.catalog, 5.9).model.id, "qwen2.5-1.5b")
        self.assertEqual(select_model(self.catalog, 6).model.id, "qwen2.5-1.5b")
        self.assertEqual(select_model(self.catalog, 7.99).model.id, "qwen2.5-1.5b")
        self.assertEqual(select_model(self.catalog, 8).model.id, "qwen3-4b")
        self.assertEqual(select_model(self.catalog, 16).model.id, "qwen3-4b")

    def test_unknown_ram_uses_the_middle_model(self):
        picked = select_model(self.catalog, None)
        self.assertEqual(picked.model.id, "qwen2.5-1.5b")
        self.assertTrue(picked.automatic)
        self.assertIsNone(picked.warning)

    def test_override_is_honored_and_warned(self):
        picked = select_model(self.catalog, 4, override="qwen3-4b")
        self.assertEqual(picked.model.id, "qwen3-4b")
        self.assertFalse(picked.automatic)
        self.assertIn("8", picked.warning or "")

    def test_unknown_override(self):
        with self.assertRaises(KeyError):
            select_model(self.catalog, 8, override="not-a-model")

    def test_tight_phone_warns_when_the_pick_is_ambitious(self):
        self.assertIsNotNone(select_model(self.catalog, 4).warning)
        self.assertIsNone(select_model(self.catalog, 6).warning)
        self.assertIsNone(select_model(self.catalog, 8).warning)

    def test_context_grows_only_when_there_is_room(self):
        big = self.catalog.model("qwen3-4b")
        self.assertEqual(context_size(big, 8), 2048)
        self.assertEqual(context_size(big, 12), 4096)

    def test_catalog_is_pinned(self):
        for model in self.catalog.models.values():
            self.assertEqual(len(model.sha256), 64)
            self.assertEqual(model.license, "Apache-2.0")
            self.assertTrue(model.url.startswith("https://huggingface.co/"))
            self.assertTrue(model.url.endswith(model.file))
        self.assertEqual(self.catalog.embedding.license, "Apache-2.0")
        engines = load_engines()
        self.assertEqual(engines["release"], "b12521")
        for asset in engines["assets"].values():
            self.assertEqual(len(asset["sha256"]), 64)
            self.assertTrue(asset["url"].endswith(asset["file"]))


class ChunkTests(unittest.TestCase):
    def test_empty_and_short(self):
        self.assertEqual(chunk_text("   \n"), [])
        one = chunk_text("The Hague.")
        self.assertEqual(one, [("The Hague.", 0, len("The Hague."))])

    def test_overlap_and_bounds(self):
        text = normalize(" ".join(f"word{i}" for i in range(400)))
        parts = chunk_text(text, size=220, overlap=50)
        self.assertGreaterEqual(len(parts), 3)
        for piece, start, end in parts:
            self.assertEqual(piece, text[start:end])
            self.assertLessEqual(len(piece), 220)
            self.assertFalse(piece[:1].isspace())
        for prev, nxt in zip(parts, parts[1:]):
            self.assertLess(nxt[1], prev[2])

    def test_document_ids_are_stable(self):
        chunks, truncated = chunk_document("doc_ab", "notes.md", "alpha\n\nbeta")
        self.assertFalse(truncated)
        self.assertEqual([chunk.id for chunk in chunks], ["doc_ab:0"])
        self.assertEqual(chunks[0].doc_name, "notes.md")

    def test_summary_plan_caps_long_text(self):
        text = "sentence. " * 2000
        parts = plan_summary(text, budget=500)
        self.assertGreater(len(parts), 1)
        self.assertLessEqual(len(parts), 6)
        self.assertTrue(all(len(part) <= 500 for part in parts))


class RetrieveTests(unittest.TestCase):
    def test_fnv_vector_is_stable(self):
        self.assertEqual(fnv1a("hague"), 767788609)
        embedder = HashingEmbedder()
        self.assertEqual(embedder.embed("The Hague"), embedder.embed("The Hague"))
        self.assertAlmostEqual(cosine(embedder.embed("hague"), embedder.embed("hague")), 1.0, places=6)

    def test_government_page_outranks_the_canals(self):
        embedder = HashingEmbedder()
        hague, _ = chunk_document("doc_hague", "the-hague.md", HAGUE)
        canals, _ = chunk_document("doc_canals", "amsterdam-canals.md", CANALS)
        chunks = hague + canals
        vectors = [embedder.embed(chunk.text) for chunk in chunks]
        query = embedder.embed("Where does the Dutch government sit?")
        hits = retrieve(query, chunks, vectors, k=2)
        self.assertEqual(hits[0].chunk.doc_name, "the-hague.md")
        canals_score = cosine(query, embedder.embed(canals[0].text))
        self.assertGreater(hits[0].score, canals_score)
        dutch = retrieve(embedder.embed("Waar zit de Nederlandse regering?"), chunks, vectors, k=1)
        self.assertEqual(dutch[0].chunk.doc_name, "the-hague.md")

    def test_unrelated_query_cites_nothing(self):
        embedder = HashingEmbedder()
        chunks, _ = chunk_document("doc_hague", "the-hague.md", HAGUE)
        vectors = [embedder.embed(chunk.text) for chunk in chunks]
        hits = retrieve(embedder.embed("quantum chromodynamics lattice"), chunks, vectors, k=3)
        self.assertEqual(hits, [])

    def test_pack_respects_the_budget(self):
        embedder = HashingEmbedder()
        text = "\n\n".join(f"Section {i} about the government in The Hague. " * 8 for i in range(6))
        chunks, _ = chunk_document("doc", "long.md", text, size=400, overlap=40)
        vectors = [embedder.embed(chunk.text) for chunk in chunks]
        hits = retrieve(embedder.embed("government Hague"), chunks, vectors, k=4)
        packed = pack_hits(hits, budget_chars=500)
        self.assertGreaterEqual(len(hits), 2)
        self.assertLess(len(packed), len(hits))
        self.assertLessEqual(sum(len(hit.chunk.text) for hit in packed), 500 + len(packed[0].chunk.text))
        self.assertEqual([hit.n for hit in packed], list(range(1, len(packed) + 1)))


class ExtractTests(unittest.TestCase):
    def test_text_and_markdown(self):
        self.assertIn("Hague", extract_bytes("note.md", HAGUE.encode()))

    def test_docx_paragraphs(self):
        xml = (
            '<?xml version="1.0"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            "<w:body><w:p><w:r><w:t>The Hague</w:t></w:r></w:p>"
            "<w:p><w:r><w:t>Den Haag</w:t></w:r></w:p></w:body></w:document>"
        )
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as archive:
            archive.writestr("word/document.xml", xml)
        text = extract_bytes("seat.docx", buf.getvalue())
        self.assertIn("The Hague", text)
        self.assertIn("Den Haag", text)

    def test_plain_and_flate_pdf(self):
        sentence = "The Dutch government sits in The Hague."
        self.assertIn("The Hague", extract_bytes("seat.pdf", _pdf(sentence, flate=False)))
        self.assertIn("The Hague", extract_bytes("seat.pdf", _pdf(sentence, flate=True)))

    def test_rejects_unknown_and_empty(self):
        with self.assertRaises(UnsupportedFile):
            extract_bytes("photo.png", b"not a document")
        with self.assertRaises(EmptyDocument):
            extract_bytes("empty.md", b"   \n")


class PromptTests(unittest.TestCase):
    def test_grounded_prompt_contains_the_source_and_forbids_guessing(self):
        chunks, _ = chunk_document("doc_hague", "the-hague.md", HAGUE)
        from chatter.retrieve import Hit

        hits = [Hit(n=1, score=0.8, chunk=chunks[0])]
        messages = build_messages("chat", "Where does the Dutch government sit?", "en", hits)
        system = messages[0]["content"]
        self.assertIn("only the numbered sources", system)
        self.assertIn("the-hague.md", system)
        self.assertIn("The Hague", system)
        self.assertEqual(messages[-1]["content"], "Where does the Dutch government sit?")

    def test_dutch_translate_prompt(self):
        messages = build_messages("translate", "Good morning", "nl", [], direction="en-nl")
        self.assertIn("Nederlands", messages[0]["content"])
        messages = build_messages("translate", "Goedemorgen", "en", [], direction="nl-en")
        self.assertIn("English", messages[0]["content"])

    def test_history_keeps_the_newest_turn(self):
        history = [
            {"role": "user", "content": "a" * 100},
            {"role": "assistant", "content": "b" * 100},
            {"role": "user", "content": "newest"},
        ]
        kept = trim_history(history, 120)
        self.assertEqual(kept[-1]["content"], "newest")
        self.assertLessEqual(sum(len(item["content"]) for item in kept), 120)

    def test_think_blocks_are_removed(self):
        self.assertEqual(strip_think("<think>secret</think>\nThe Hague."), "The Hague.")


class I18nTests(unittest.TestCase):
    def test_both_locales_cover_the_same_keys(self):
        data = strings()
        self.assertEqual(set(data["en"]), set(data["nl"]))
        for key, value in data["en"].items():
            self.assertTrue(value.strip())
            self.assertTrue(data["nl"][key].strip())

    def test_interpolation_and_fallback(self):
        self.assertIn("notes.md", t("en", "added", name="notes.md"))
        self.assertEqual(t("fr", "offline"), t("en", "offline"))


class EngineTests(unittest.TestCase):
    def test_platform_keys(self):
        self.assertEqual(platform_key("Linux", "x86_64"), "ubuntu-x64")
        self.assertEqual(platform_key("Darwin", "arm64"), "macos-arm64")
        self.assertEqual(platform_key("Windows", "AMD64"), "win-x64")


class DownloadTests(unittest.TestCase):
    def test_checksum_keeps_a_match_and_discards_a_miss(self):
        payload = b"hello chatter"
        digest = hashlib.sha256(payload).hexdigest()
        server = _serve(payload)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            dest = Path(self.id().replace(".", "_") + ".bin")
            # unique temp next to cwd would be messy; use the server dir via Temporary
            from tempfile import TemporaryDirectory

            with TemporaryDirectory() as tmp:
                good = Path(tmp) / "good.bin"
                download_file(f"http://127.0.0.1:{port}/file", good, digest)
                self.assertEqual(good.read_bytes(), payload)
                download_file(f"http://127.0.0.1:{port}/file", good, digest)
                bad = Path(tmp) / "bad.bin"
                with self.assertRaises(ChecksumError):
                    download_file(f"http://127.0.0.1:{port}/file", bad, "0" * 64)
                self.assertFalse(bad.exists())
                self.assertFalse(Path(str(bad) + ".part").exists())
        finally:
            server.shutdown()
            server.server_close()
        del dest


def _pdf(text: str, flate: bool) -> bytes:
    stream = f"BT ({text}) Tj ET".encode()
    extra = ""
    if flate:
        stream = zlib.compress(stream)
        extra = "/Filter /FlateDecode "
    return (
        b"%PDF-1.4\n1 0 obj << /Length "
        + str(len(stream)).encode()
        + b" "
        + extra.encode()
        + b">>\nstream\n"
        + stream
        + b"\nendstream\nendobj\n%%EOF\n"
    )


def _serve(payload: bytes) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, fmt, *args):
            return

    return ThreadingHTTPServer(("127.0.0.1", 0), Handler)


class AskTests(unittest.TestCase):
    def test_excerpt_mode_quotes_the_hague_and_not_the_canals(self):
        from tempfile import TemporaryDirectory

        from chatter.app import ChatterApp

        with TemporaryDirectory() as tmp:
            app = ChatterApp(Path(tmp))
            app.import_examples()
            result = app.ask({"mode": "chat", "text": "Where does the Dutch government sit?", "locale": "en"})
            self.assertEqual(result["engine"], "excerpt")
            self.assertIn("The Hague", result["answer"])
            self.assertEqual(result["sources"][0]["docName"], "the-hague.md")
            self.assertNotIn("Rijksmuseum", result["answer"])

    def test_mock_model_stays_on_the_source(self):
        from tempfile import TemporaryDirectory

        from chatter.app import ChatterApp

        with TemporaryDirectory() as tmp:
            app = ChatterApp(Path(tmp), mock=True)
            app.import_examples()
            result = app.ask({"mode": "chat", "text": "Where does the Dutch government sit?"})
            self.assertEqual(result["engine"], "mock")
            self.assertIn("The Hague", result["answer"])
            self.assertIn("rehearsal", (result["warning"] or "").lower())

    def test_rewrite_without_a_model_refuses(self):
        from tempfile import TemporaryDirectory

        from chatter.app import ChatterApp, NoModelError

        with TemporaryDirectory() as tmp:
            app = ChatterApp(Path(tmp))
            with self.assertRaises(NoModelError):
                app.ask({"mode": "rewrite", "text": "See you tomorrow."})


class ServerTests(unittest.TestCase):
    def test_desk_round_trip(self):
        from tempfile import TemporaryDirectory

        from chatter.app import ChatterApp
        from chatter.server import make_server
        import urllib.request

        with TemporaryDirectory() as tmp:
            app = ChatterApp(Path(tmp), mock=True)
            server = make_server(app, "127.0.0.1", 0)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f"http://127.0.0.1:{server.server_address[1]}"
            try:
                page = urllib.request.urlopen(base + "/").read().decode()
                self.assertIn("Chatter", page)
                self.assertNotIn("fonts.googleapis", page)
                self.assertNotIn("<script src", page)
                added = json.load(urllib.request.urlopen(urllib.request.Request(
                    base + "/api/examples", data=b"{}", method="POST"
                )))
                self.assertGreaterEqual(len(added["added"]), 2)
                body = json.dumps({
                    "mode": "chat",
                    "text": "Where does the Dutch government sit?",
                    "locale": "nl",
                }).encode()
                result = json.load(urllib.request.urlopen(urllib.request.Request(
                    base + "/api/ask", data=body, headers={"Content-Type": "application/json"}, method="POST"
                )))
                self.assertIn("The Hague", result["answer"])
                self.assertEqual(result["sources"][0]["docName"], "the-hague.md")
                status = json.load(urllib.request.urlopen(base + "/api/status"))
                self.assertIn(status["selection"]["modelId"], {"qwen2.5-0.5b", "qwen2.5-1.5b", "qwen3-4b"})
            finally:
                server.shutdown()
                server.server_close()
                app.close()


if __name__ == "__main__":
    unittest.main()
