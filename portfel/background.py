"""Działanie w tle na Windows: autostart, start bez okna i nasłuch dla telefonu.

Autostart to wpis w kluczu Run bieżącego użytkownika. Nie wymaga uprawnień administratora
i widać go w Menedżerze zadań na karcie „Aplikacje autostartu”.
"""

from __future__ import annotations

import logging
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable

import uvicorn

from .phone import PhoneAccess, lan_address

log = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "portfel-w-tle.pyw"
NAME = "Portfel"
RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
MAX_COMMAND = 260  # dłuższych poleceń Windows nie uruchamia z klucza Run
SUPPORTED = sys.platform == "win32"


def windowless_python() -> Path:
    return Path(sys.executable).with_name("pythonw.exe")


def command(extra: list[str]) -> list[str]:
    return [str(windowless_python()), str(SCRIPT), *extra]


def _winreg():
    import winreg

    return winreg


def _delete(path: str) -> None:
    winreg = _winreg()
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, NAME)
    except FileNotFoundError:
        pass


def autostart_command() -> str | None:
    """Polecenie z autostartu albo None, gdy go nie ma lub wyłączono go w Menedżerze zadań."""
    if not SUPPORTED:
        return None
    winreg = _winreg()
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN) as key:
            value = winreg.QueryValueEx(key, NAME)[0]
    except FileNotFoundError:
        return None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, APPROVED) as key:
            state = winreg.QueryValueEx(key, NAME)[0]
        if state and state[0] % 2:  # nieparzysty pierwszy bajt oznacza „wyłączone”
            return None
    except FileNotFoundError:
        pass
    return value


def set_autostart(on: bool, extra: list[str]) -> None:
    if not on:
        _delete(RUN)
        return
    line = subprocess.list2cmdline(command(extra))
    if len(line) > MAX_COMMAND:
        raise ValueError("Ścieżka do programu jest za długa na autostart. Przenieś folder bliżej, np. do C:\\Portfel.")
    winreg = _winreg()
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN) as key:
        winreg.SetValueEx(key, NAME, 0, winreg.REG_SZ, line)
    _delete(APPROVED)


def spawn(extra: list[str]) -> None:
    """Uruchamia program bez okna. Działa dalej po zamknięciu okna, z którego wystartował."""
    flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
    subprocess.Popen(
        command(extra), cwd=ROOT, creationflags=flags, close_fds=True,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


class HomeListener:
    """Drugi nasłuch, tylko na adresie w sieci domowej.

    Adres bywa nieznany tuż po starcie Windows i zmienia się po uśpieniu lub zmianie Wi-Fi,
    dlatego co kilkanaście sekund sprawdzamy go od nowa.
    """

    def __init__(self, app, phone: PhoneAccess, find: Callable[[], str | None] = lan_address, interval: float = 15):
        self.app, self.phone, self.find, self.interval = app, phone, find, interval
        self.wake = threading.Event()
        self._stopping = False
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self.check()
        threading.Thread(target=self._loop, daemon=True, name="telefon").start()

    def _loop(self) -> None:
        while not self._stopping:
            self.wake.wait(self.interval)
            self.wake.clear()
            if not self._stopping:
                try:
                    self.check()
                except Exception:
                    log.exception("Nie udało się sprawdzić sieci domowej")

    def check(self) -> None:
        address = self.find() if self.phone.enabled else None
        alive = self._thread is not None and self._thread.is_alive()
        if address == self.phone.address and alive == bool(address):
            return
        self._close()
        self.phone.address = address
        if address:
            # Nagłówków pośredników nie słuchamy: o tym, kto pyta, decyduje adres połączenia.
            config = uvicorn.Config(
                self.app, host=address, port=self.phone.port, log_level="warning", proxy_headers=False, lifespan="off"
            )
            self._server = uvicorn.Server(config)
            self._thread = threading.Thread(target=self._run, args=(self._server,), daemon=True, name="telefon-serwer")
            self._thread.start()
            for _ in range(60):  # kod QR ma sens dopiero, gdy adres odpowiada
                if self._server.started or not self._thread.is_alive():
                    break
                time.sleep(0.05)

    def _run(self, server: uvicorn.Server) -> None:
        try:
            server.run()
        except SystemExit:
            # uvicorn tak zgłasza zajęty port albo adres, który właśnie zniknął; spróbujemy ponownie.
            log.warning("Nie mogę słuchać na adresie dla telefonu, spróbuję ponownie")

    def _close(self) -> None:
        if self._server and self._thread:
            self._server.should_exit = True
            self._thread.join(timeout=10)
        self._server = self._thread = None

    def stop(self) -> None:
        self._stopping = True
        self.wake.set()
        self._close()
