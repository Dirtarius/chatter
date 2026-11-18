from __future__ import annotations

import json
import logging
import re
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from chatter.app import ChatterApp, NoModelError
from chatter.extract import EmptyDocument, UnsupportedFile
from chatter.i18n import strings

log = logging.getLogger("chatter")
_DOC_ID = re.compile(r"^doc_[a-f0-9]+$")
_MAX_BODY = 30_000_000
_WEB = Path(__file__).resolve().parent / "web" / "index.html"


class ChatterServer(ThreadingHTTPServer):
    allow_reuse_address = True


def make_server(app: ChatterApp, host: str = "127.0.0.1", port: int = 47331) -> ChatterServer:
    handler = _handler_factory(app)
    return ChatterServer((host, port), handler)


def _handler_factory(app: ChatterApp):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args) -> None:
            log.debug(fmt, *args)

        def do_GET(self) -> None:
            path = urllib.parse.urlparse(self.path).path
            try:
                if path == "/":
                    page = _WEB.read_bytes()
                    self._send(200, page, "text/html; charset=utf-8")
                elif path == "/api/health":
                    self._send(200, {"status": "ok"})
                elif path == "/api/status":
                    self._send(200, app.status())
                elif path == "/api/strings":
                    self._send(200, strings())
                elif path == "/api/documents":
                    self._send(200, {"documents": app.documents()})
                else:
                    self._send(404, {"error": "not-found"})
            except Exception as exc:
                self._fail(exc)

        def do_POST(self) -> None:
            path = urllib.parse.urlparse(self.path).path
            body = self._read_json()
            if body is None:
                return
            try:
                if path == "/api/ask":
                    self._send(200, app.ask(body))
                elif path == "/api/documents":
                    if body.get("dataBase64"):
                        doc = app.add_base64(str(body.get("name") or "file"), str(body["dataBase64"]))
                    else:
                        doc = app.add_text(str(body.get("name") or "note.md"), str(body.get("text") or ""))
                    self._send(201, doc)
                elif path == "/api/examples":
                    self._send(200, {"added": app.import_examples()})
                elif path == "/api/settings":
                    self._send(200, app.update_settings(body))
                elif path == "/api/download":
                    app.start_download(str(body.get("id") or ""))
                    self._send(202, app.status())
                elif path == "/api/engine":
                    app.start_engine_install()
                    self._send(202, app.status())
                else:
                    self._send(404, {"error": "not-found"})
            except Exception as exc:
                self._fail(exc)

        def do_DELETE(self) -> None:
            path = urllib.parse.urlparse(self.path).path
            prefix = "/api/documents/"
            if not path.startswith(prefix):
                self._send(404, {"error": "not-found"})
                return
            doc_id = urllib.parse.unquote(path[len(prefix) :])
            if not _DOC_ID.match(doc_id):
                self._send(400, {"error": "bad-request", "message": "Unknown document."})
                return
            try:
                if not app.delete_document(doc_id):
                    self._send(404, {"error": "not-found"})
                    return
                self._send(200, {"ok": True})
            except Exception as exc:
                self._fail(exc)

        def _read_json(self):
            length = int(self.headers.get("Content-Length") or 0)
            if length > _MAX_BODY:
                self._send(413, {"error": "too-large", "message": "That request is too large."})
                return None
            raw = self.rfile.read(length) if length else b""
            if not raw:
                return {}
            try:
                data = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._send(400, {"error": "bad-request", "message": "The request was not valid JSON."})
                return None
            if not isinstance(data, dict):
                self._send(400, {"error": "bad-request", "message": "The request was not a JSON object."})
                return None
            return data

        def _fail(self, exc: Exception) -> None:
            if isinstance(exc, NoModelError):
                self._send(409, {"error": "no-model", "message": str(exc)})
                return
            if isinstance(exc, UnsupportedFile):
                self._send(415, {"error": "unsupported", "message": "Chatter can read PDF, Word, text, and markdown."})
                return
            if isinstance(exc, EmptyDocument):
                self._send(422, {"error": "empty", "message": "That file had no text Chatter could read."})
                return
            if isinstance(exc, (ValueError, KeyError)):
                self._send(400, {"error": "bad-request", "message": str(exc)})
                return
            log.exception("request failed")
            self._send(500, {"error": "failed", "message": str(exc)})

        def _send(self, code: int, payload, content_type: str = "application/json; charset=utf-8") -> None:
            if isinstance(payload, (bytes, bytearray)):
                data = bytes(payload)
            else:
                data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

    return Handler
