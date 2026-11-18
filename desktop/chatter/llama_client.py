from __future__ import annotations

import json
import socket
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

from chatter.prompts import strip_think


class LlamaError(RuntimeError):
    pass


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class LlamaClient:
    def __init__(self, base_url: str):
        self.base_url = base_url.rstrip("/")

    def healthy(self) -> bool:
        try:
            with urllib.request.urlopen(self.base_url + "/health", timeout=2) as response:
                return response.status == 200
        except (urllib.error.URLError, TimeoutError, OSError):
            return False

    def chat(
        self,
        messages: list[dict],
        max_tokens: int = 256,
        temperature: float = 0.2,
    ) -> tuple[str, dict]:
        payload = self._post(
            "/v1/chat/completions",
            {
                "messages": messages,
                "max_tokens": max_tokens,
                "temperature": temperature,
            },
            timeout=180,
        )
        try:
            content = payload["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LlamaError("The local model returned a response without text.") from exc
        return strip_think(content or ""), payload.get("timings") or {}

    def embed(self, text: str) -> list[float]:
        payload = self._post("/v1/embeddings", {"input": text}, timeout=60)
        try:
            return [float(value) for value in payload["data"][0]["embedding"]]
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise LlamaError("The embedding model returned no vector.") from exc

    def _post(self, path: str, body: dict, timeout: int) -> dict:
        data = json.dumps(body).encode("utf-8")
        request = urllib.request.Request(
            self.base_url + path,
            data=data,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:500]
            raise LlamaError(f"The local model returned {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise LlamaError(f"The local model is not answering: {exc.reason}") from exc


class LlamaProcess:
    def __init__(
        self,
        binary: Path,
        model: Path,
        log_path: Path,
        context: int = 2048,
        threads: int = 4,
        embedding: bool = False,
        timeout: float = 180,
    ):
        self.binary = binary
        self.model = model
        self.log_path = log_path
        self.context = context
        self.threads = threads
        self.embedding = embedding
        self.timeout = timeout
        self.proc: subprocess.Popen | None = None
        self.url = ""
        self._log = None

    def start(self) -> str:
        if self.proc and self.proc.poll() is None and self.url:
            return self.url
        port = free_port()
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._log = open(self.log_path, "ab")
        args = [
            str(self.binary),
            "-m",
            str(self.model),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "-c",
            str(self.context),
            "-t",
            str(self.threads),
            "--no-webui",
            "-ngl",
            "0",
        ]
        if self.embedding:
            args.append("--embeddings")
        else:
            args.extend(["--reasoning", "off"])
        self.proc = subprocess.Popen(
            args,
            stdout=self._log,
            stderr=subprocess.STDOUT,
            cwd=str(self.binary.parent),
        )
        self.url = f"http://127.0.0.1:{port}"
        client = LlamaClient(self.url)
        deadline = time.time() + self.timeout
        while time.time() < deadline:
            if self.proc.poll() is not None:
                raise LlamaError("llama-server exited before it was ready.\n" + self.tail())
            if client.healthy():
                return self.url
            time.sleep(0.25)
        self.stop()
        raise LlamaError("llama-server did not become ready in time.\n" + self.tail())

    def stop(self) -> None:
        proc = self.proc
        self.proc = None
        if proc and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        if self._log:
            self._log.close()
            self._log = None

    def tail(self) -> str:
        if not self.log_path.is_file():
            return ""
        data = self.log_path.read_bytes()[-4000:]
        return data.decode("utf-8", "replace")


class MockClient:
    """A stand-in so the desk can be clicked through without a weight file.

    It quotes the first supplied source when there is one, and otherwise
    echoes the user text with a marker. The UI calls this a rehearsal.
    """

    def chat(
        self,
        messages: list[dict],
        max_tokens: int = 256,
        temperature: float = 0.2,
    ) -> tuple[str, dict]:
        del max_tokens, temperature
        system = messages[0]["content"] if messages else ""
        user = messages[-1]["content"] if messages else ""
        marker = "\n[1] "
        if marker in system:
            snippet = system.split(marker, 1)[1].split("\n\n[", 1)[0].strip()
            first_line = snippet.split("\n", 1)[-1].strip()
            return first_line, {"predicted_per_second": 0}
        return f"[rehearsal] {user[:400]}", {"predicted_per_second": 0}
