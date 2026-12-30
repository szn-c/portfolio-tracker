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
from datetime import date, datetime
from pathlib import Path

import uvicorn

from . import __version__, background
from .app import create_app
from .background import HomeListener
from .db import get_settings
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


def stop_background(url: str) -> bool:
    """Zamyka program działający w tle, np. starszą wersję przed aktualizacją."""
    try:
        direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        direct.open(urllib.request.Request(f"{url}/api/quit", method="POST"), timeout=5).close()
    except (OSError, ValueError):
        return False
    port = int(url.rsplit(":", 1)[1])
    for _ in range(40):
        if not port_open(port):
            return True
        time.sleep(0.25)
    return False


def write_log(data: Path) -> None:
    """Bez okna nie ma gdzie pisać, więc komunikaty trafiają do pliku. Stary plik zaczynamy od nowa po 1 MB."""
    path = data / "program.log"
    data.mkdir(parents=True, exist_ok=True)
    mode = "w" if path.exists() and path.stat().st_size > 1_000_000 else "a"
    sys.stdout = sys.stderr = open(path, mode, encoding="utf-8", buffering=1)  # noqa: SIM115


def go_to_background(args: argparse.Namespace, extra: list[str], url: str) -> None:
    """start-w-tle.bat: włącza autostart, uruchamia program bez okna i kończy się."""
    if not background.SUPPORTED:
        sys.exit("Działanie w tle jest na razie przygotowane tylko dla Windows.")
    if port_open(args.port):
        other = running_program(url)
        if not (other and other.get("background") and stop_background(url)):
            sys.exit("Tracker jest otwarty w innym oknie. Zamknij to okno i uruchom ten plik ponownie.")
    try:
        background.set_autostart(True, extra)
        print("Autostart włączony: tracker uruchomi się razem z Windows.")
    except (OSError, ValueError) as error:
        print(f"Nie udało się włączyć autostartu. {error}")
    background.spawn(extra)
    for _ in range(120):
        if port_open(args.port):
            print(f"Portfel {__version__} działa w tle pod adresem {url}")
            print("To okno możesz zamknąć. Program wyłączysz na stronie, w zakładce Dane.")
            if not args.bez_przegladarki:
                webbrowser.open(f"{url}/#dane")
            return
        time.sleep(0.5)
    sys.exit("Program nie wystartował. Przyczyna powinna być w pliku dane\\program.log.")


def open_when_ready(port: int, url: str) -> None:
    for _ in range(120):
        if port_open(port):
            webbrowser.open(url)
            return
        time.sleep(0.5)


def main(argv: list[str] | None = None) -> None:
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
    parser.add_argument("--w-tle", action="store_true", help="Windows: uruchom bez okna i razem z systemem")
    parser.add_argument("--tlo", action="store_true", help=argparse.SUPPRESS)  # tak startuje sam program w tle
    args = parser.parse_args(argv)

    data = args.dane or Path("dane-demo" if args.demo else os.environ.get("PORTFEL_DANE", "dane"))
    if args.w_tle:
        extra = [f"--port={args.port}"] if args.port != parser.get_default("port") else []
        extra += [f"--dane={args.dane.resolve()}"] if args.dane else []
        extra += [f"--adres={args.adres}"] if args.adres else []
        extra += ["--demo"] if args.demo else []
        go_to_background(args, extra, f"http://127.0.0.1:{args.port}")
        return
    if args.tlo:
        write_log(data)
        args.telefon = args.bez_przegladarki = True
        if port_open(args.port):
            sys.exit(f"{datetime.now():%Y-%m-%d %H:%M} Port {args.port} jest zajęty, nie uruchamiam drugi raz.")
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
        if args.adres and not is_home_address(args.adres):
            sys.exit(f"{args.adres} nie jest adresem w sieci domowej.")
        phone = PhoneAccess(data / "telefon.json", None, port)
    app = create_app(
        data, demo=args.demo, phone=phone, in_background=args.tlo, start_args=[a for a in argv or [] if a != "--tlo"]
    )
    listener = None
    if phone:
        if args.tlo:
            with app.state.db.connect() as conn:
                phone.enabled = get_settings(conn)["phone_in_background"] == "1"
        find = (lambda: args.adres) if args.adres else lan_address
        listener = app.state.listener = HomeListener(app, phone, find)
        listener.start()
    if args.demo:
        seed(app.state.db, date.today())
    print(f"Portfel {__version__} działa pod adresem {url}  (zamknięcie: Ctrl+C)", flush=True)
    if phone:
        where = f"Telefon w tym samym Wi-Fi: {phone.url}" if phone.address else "Nie widzę jeszcze domowej sieci. Połącz komputer z Wi-Fi."
        if not args.tlo:
            print(f"\n{where}\nKod dostępu: {phone.shown_code}")
            print("Kod QR jest na otwartej stronie. Gdy Windows zapyta o zaporę, zezwól dla sieci prywatnych.\n", flush=True)
        url += "/#telefon"
    if not args.bez_przegladarki:
        threading.Thread(target=open_when_ready, args=(port, url), daemon=True).start()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", proxy_headers=False))
    app.state.quit = lambda: setattr(server, "should_exit", True)
    try:
        server.run()
    except KeyboardInterrupt:
        pass
    finally:
        if listener:
            listener.stop()


if __name__ == "__main__":
    main()
