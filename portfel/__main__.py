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
from .phone import PhoneAccess, is_home_address, lan_address


def port_open(port: int) -> bool:
    with socket.socket() as probe:
        probe.settimeout(1)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def running_program(url: str) -> dict | None:
    """Wersja, folder danych i tryb programu działającego pod tym adresem."""
    try:
        direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with direct.open(f"{url}/api/state", timeout=5) as response:
            return json.load(response).get("program")
    except (OSError, ValueError, AttributeError):
        return None


def same_program(url: str, data: Path) -> bool:
    """Czy pod tym adresem działa ta sama wersja na tych samych danych."""
    other = running_program(url) or {}
    return other.get("version") == __version__ and other.get("data") == str(data.resolve())


def listen(addresses: list[str], port: int) -> list[socket.socket]:
    """Gniazda tylko na podanych adresach, żeby nie wystawiać programu np. w sieci VPN."""
    sockets = []
    for address in addresses:
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if os.name != "nt":
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind((address, port))
        sockets.append(listener)
    return sockets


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
    parser.add_argument("--telefon", action="store_true", help="wpuść telefon z domowej sieci Wi-Fi, po podaniu kodu")
    parser.add_argument("--adres", help="adres tego komputera w sieci domowej, gdy wykryty jest zły")
    args = parser.parse_args()

    data = args.dane or Path("dane-demo" if args.demo else os.environ.get("PORTFEL_DANE", "dane"))
    port = args.port
    while port_open(port):
        url = f"http://127.0.0.1:{port}"
        if same_program(url, data):
            if args.telefon and not (running_program(url) or {}).get("phone"):
                sys.exit("Portfel już działa bez trybu na telefon. Zamknij tamto okno i uruchom ten plik ponownie.")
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
    phone = None
    if args.telefon:
        address = args.adres or lan_address()
        if not address or not is_home_address(address):
            sys.exit("Nie widzę domowej sieci. Połącz komputer z tym samym Wi-Fi co telefon i spróbuj ponownie.")
        phone = PhoneAccess(data / "telefon.json", address, port)
        try:
            sockets = listen(["127.0.0.1", address], port)
        except OSError:
            sys.exit(f"Nie mogę użyć adresu {address}. Sprawdź połączenie z siecią albo podaj inny: --adres 192.168.x.x")
    else:
        sockets = listen(["127.0.0.1"], port)
    app = create_app(data, demo=args.demo, phone=phone)
    if args.demo:
        seed(app.state.db, date.today())
    print(f"Portfel {__version__} działa pod adresem {url}  (zamknięcie: Ctrl+C)", flush=True)
    if phone:
        print(f"\nTelefon w tym samym Wi-Fi: {phone.url}\nKod dostępu: {phone.shown_code}")
        print("Kod QR jest na otwartej stronie. Gdy Windows zapyta o zaporę, zezwól dla sieci prywatnych.\n", flush=True)
        url += "/#telefon"
    if not args.bez_przegladarki:
        threading.Thread(target=open_when_ready, args=(port, url), daemon=True).start()
    # Nagłówków pośredników nie słuchamy: o tym, kto pyta, decyduje adres połączenia.
    config = uvicorn.Config(app, log_level="warning", proxy_headers=False)
    try:
        uvicorn.Server(config).run(sockets=sockets)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
