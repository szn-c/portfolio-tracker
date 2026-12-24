"""Uruchamianie: `python -m portfel` albo `portfel`."""

from __future__ import annotations

import argparse
import os
import socket
import sys
import threading
import webbrowser
from datetime import date
from pathlib import Path

import uvicorn

from .app import create_app
from .demo import seed


def main() -> None:
    parser = argparse.ArgumentParser(prog="portfel", description="Lokalny tracker portfela z XTB")
    parser.add_argument("--port", type=int, default=8420)
    parser.add_argument("--dane", type=Path, help="folder z bazą i eksportami (domyślnie ./dane)")
    parser.add_argument("--demo", action="store_true", help="zmyślony portfel w osobnym folderze")
    parser.add_argument("--bez-przegladarki", action="store_true", help="nie otwieraj strony po starcie")
    args = parser.parse_args()

    default = "dane-demo" if args.demo else os.environ.get("PORTFEL_DANE", "dane")
    app = create_app(args.dane or Path(default), demo=args.demo)
    if args.demo:
        seed(app.state.db, date.today())

    url = f"http://127.0.0.1:{args.port}"
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", args.port)) == 0:
            sys.exit(f"Port {args.port} jest zajęty. Program może już działać pod adresem {url}.\n"
                     f"Inny port: python -m portfel --port {args.port + 1}")
    print(f"Portfel działa pod adresem {url}  (zamknięcie: Ctrl+C)")
    if not args.bez_przegladarki:
        threading.Timer(1.0, webbrowser.open, [url]).start()
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
