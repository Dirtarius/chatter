from __future__ import annotations

import argparse
import sys
from pathlib import Path

from chatter import __version__
from chatter.app import ChatterApp, NoModelError
from chatter.paths import default_data_dir
from chatter.ram import total_ram_gb
from chatter.select import select_model


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        argv = ["serve"]
    parser = argparse.ArgumentParser(
        prog="chatter",
        description="Chatter: a local desk for a model that does not send a bill.",
    )
    parser.add_argument("--version", action="version", version=f"chatter {__version__}")
    sub = parser.add_subparsers(dest="cmd", required=True)

    serve = sub.add_parser("serve", help="Open the local web desk")
    _add_common(serve)
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=47331)

    ask = sub.add_parser("ask", help="Ask once, on the terminal")
    _add_common(ask)
    ask.add_argument("text")
    ask.add_argument("--file", action="append", default=[])
    ask.add_argument("--mode", default="chat", choices=["chat", "summarize", "rewrite", "translate"])
    ask.add_argument("--locale", choices=["en", "nl"])
    ask.add_argument("--tone", default="formal", choices=["formal", "friendly", "shorter"])
    ask.add_argument("--direction", default="en-nl", choices=["en-nl", "nl-en"])

    imp = sub.add_parser("import", help="Add a file to the library")
    _add_common(imp)
    imp.add_argument("path")

    download = sub.add_parser("download", help="Download a pinned model and verify it")
    _add_common(download)
    download.add_argument("model", help="A model id, or 'embedding'")

    engine = sub.add_parser("install-engine", help="Download llama-server and verify it")
    _add_common(engine)

    models = sub.add_parser("models", help="Show the automatic pick for this machine")
    _add_common(models)

    args = parser.parse_args(argv)
    try:
        if args.cmd == "serve":
            return cmd_serve(args)
        if args.cmd == "ask":
            return cmd_ask(args)
        if args.cmd == "import":
            return cmd_import(args)
        if args.cmd == "download":
            return cmd_download(args)
        if args.cmd == "install-engine":
            return cmd_engine(args)
        if args.cmd == "models":
            return cmd_models(args)
    except KeyboardInterrupt:
        print("\nStopped.", file=sys.stderr)
        return 130
    except (NoModelError, ValueError, KeyError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 2


def _add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--data-dir", default=None, help="Where models and the library live")
    parser.add_argument("--mock", action="store_true", help="Use the rehearsal model instead of llama.cpp")


def _app(args) -> ChatterApp:
    data = Path(args.data_dir) if args.data_dir else default_data_dir()
    return ChatterApp(data, mock=getattr(args, "mock", False))


def cmd_serve(args) -> int:
    if args.host not in {"127.0.0.1", "localhost", "::1"}:
        print(
            f"Warning: {args.host} is not only this machine. Anyone who can reach the port can read the library.",
            file=sys.stderr,
        )
    app = _app(args)
    from chatter.server import make_server

    server = make_server(app, args.host, args.port)
    url = f"http://{args.host}:{server.server_address[1]}"
    print(f"Chatter is on {url}")
    print("Tokens still happen. The invoice does not. Ctrl-C closes the desk.")
    try:
        server.serve_forever()
    finally:
        server.server_close()
        app.close()
    return 0


def cmd_ask(args) -> int:
    app = _app(args)
    try:
        for raw in args.file:
            path = Path(raw)
            app.add_base64(path.name, _b64(path.read_bytes()))
        result = app.ask(
            {
                "mode": args.mode,
                "text": args.text,
                "locale": args.locale,
                "tone": args.tone,
                "direction": args.direction,
            }
        )
    finally:
        app.close()
    if result.get("warning"):
        print(result["warning"], file=sys.stderr)
    print(result["answer"])
    for source in result["sources"]:
        print(f"\n[{source['n']}] {source['docName']}  ({source['score']})", file=sys.stderr)
    return 0


def cmd_import(args) -> int:
    app = _app(args)
    path = Path(args.path)
    doc = app.add_base64(path.name, _b64(path.read_bytes()))
    print(f"Added {doc['name']} ({doc['chars']} characters)")
    return 0


def cmd_download(args) -> int:
    app = _app(args)
    print(f"Downloading {args.model}. The file is kept only if the checksum matches.")

    def progress(done: int, total: int) -> None:
        if total:
            print(f"\r{done / total * 100:5.1f}%  {done}/{total}", end="", flush=True)
        else:
            print(f"\r{done} bytes", end="", flush=True)

    if args.model in {app.catalog.embedding.id, "embedding"}:
        spec = app.catalog.embedding
        dest = app.embedding_path()
    else:
        spec = app.catalog.model(args.model)
        dest = app.model_path(spec)
    from chatter.download import download_file

    download_file(spec.url, dest, spec.sha256, progress=progress)
    print(f"\nVerified {dest}")
    return 0


def cmd_engine(args) -> int:
    app = _app(args)
    print("Installing llama-server. The archive is kept only if the checksum matches.")

    def progress(done: int, total: int) -> None:
        if total:
            print(f"\r{done / total * 100:5.1f}%", end="", flush=True)

    from chatter.engine import install_engine

    binary = install_engine(app.data_dir, progress=progress)
    print(f"\nEngine ready: {binary}")
    return 0


def cmd_models(args) -> int:
    del args
    from chatter.catalog import load_catalog

    catalog = load_catalog()
    ram = total_ram_gb()
    selection = select_model(catalog, ram)
    if ram is None:
        print("RAM: unreadable")
    else:
        print(f"RAM: {ram:.1f} GB")
    print(f"Automatic pick: {selection.model.name}")
    print(selection.reason)
    if selection.warning:
        print(selection.warning)
    for model in catalog.ordered():
        mark = "*" if model.id == selection.model.id else " "
        print(f" {mark} {model.id:16} {model.parameters:>4}  {model.quant:7}  {model.license}  {model.bytes} bytes")
    return 0


def _b64(data: bytes) -> str:
    import base64

    return base64.b64encode(data).decode("ascii")
