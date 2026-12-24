"""Uruchamianie: `python -m portfel` albo `portfel`."""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from datetime import date
from pathlib import Path

import uvicorn

from . import __version__
from .app import create_app
from .demo import seed


def port_open(port: int) -> bool:
    with socket.socket() as probe:
        probe.settimeout(1)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def same_program(url: str, data: Path) -> bool:
    """Czy pod tym adresem działa ta sama wersja na tych samych danych."""
    try:
        direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with direct.open(f"{url}/api/state", timeout=5) as response:
            return json.load(response).get("program") == {"version": __version__, "data": str(data.resolve())}
    except (OSError, ValueError, AttributeError):
        return False


def open_when_ready(port: int, url: str) -> None:
    for _ in range(120):
        if port_open(port):
            webbrowser.open(url)
            return
        time.sleep(0.5)


def main() -> None:
    # Konsola Windows bywa w kodowaniu bez polskich liter; komunikat nie może zatrzymać programu.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(prog="portfel", description="Lokalny tracker portfela z XTB")
    parser.add_argument("--port", type=int, default=8420)
    parser.add_argument("--dane", type=Path, help="folder z bazą i eksportami (domyślnie ./dane)")
    parser.add_argument("--demo", action="store_true", help="zmyślony portfel w osobnym folderze")
    parser.add_argument("--bez-przegladarki", action="store_true", help="nie otwieraj strony po starcie")
    args = parser.parse_args()

    data = args.dane or Path("dane-demo" if args.demo else os.environ.get("PORTFEL_DANE", "dane"))
    port = args.port
    while port_open(port):
        url = f"http://127.0.0.1:{port}"
        if same_program(url, data):
            print(f"Portfel już działa pod adresem {url}")
            if not args.bez_przegladarki:
                webbrowser.open(url)
            return
        port += 1
        if port > args.port + 20:
            sys.exit(f"Porty od {args.port} do {port - 1} są zajęte. Zamknij inne okna programu i spróbuj ponownie.")
    if port != args.port:
        print("Uwaga: działa jeszcze inne okno programu, być może ze starszą wersją. Możesz je zamknąć.")
    url = f"http://127.0.0.1:{port}"
    app = create_app(data, demo=args.demo)
    if args.demo:
        seed(app.state.db, date.today())
    print(f"Portfel {__version__} działa pod adresem {url}  (zamknięcie: Ctrl+C)", flush=True)
    if not args.bez_przegladarki:
        threading.Thread(target=open_when_ready, args=(port, url), daemon=True).start()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
