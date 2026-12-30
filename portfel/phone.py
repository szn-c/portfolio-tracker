"""Tryb na telefon: adres w sieci domowej, kod dostępu i sesje.

Program słucha wtedy także w sieci lokalnej. Komputer, na którym działa, wchodzi jak dotąd
bez kodu; każde inne urządzenie musi go podać. Połączenie nie jest szyfrowane.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import socket
import threading
import time
from pathlib import Path

import segno

COOKIE = "portfel_telefon"
COOKIE_AGE = 180 * 86400
# Bez znaków, które łatwo pomylić: 0/O, 1/I/L.
ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
CODE_LENGTH = 8
MAX_ATTEMPTS, LOCK_SECONDS = 5, 60


def lan_address() -> str | None:
    """Adres tego komputera w sieci domowej. Połączenie UDP niczego nie wysyła, tylko wybiera kartę."""
    candidates = []
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))
            candidates.append(probe.getsockname()[0])
        except OSError:
            pass
    try:
        candidates += socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        pass
    return next((a for a in candidates if is_home_address(a)), None)


def is_home_address(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    return ip.version == 4 and any(
        ip in ipaddress.ip_network(net) for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    )


class PhoneAccess:
    """Kod dostępu zapisany w folderze danych, żeby telefon nie musiał go podawać po każdym starcie."""

    def __init__(self, path: Path, address: str | None, port: int):
        # Adres jest nieznany, dopóki komputer nie połączy się z siecią domową.
        self.path, self.address, self.port = path, address, port
        self.enabled = True
        self._lock = threading.Lock()
        self._failures: dict[str, tuple[int, float]] = {}
        try:
            stored = json.loads(path.read_text(encoding="utf-8"))
            self.code, self._secret = str(stored["code"]), str(stored["secret"])
        except (OSError, ValueError, KeyError, TypeError):
            self.reset()

    @property
    def url(self) -> str:
        return f"http://{self.address}:{self.port}"

    @property
    def shown_code(self) -> str:
        return f"{self.code[:4]}-{self.code[4:]}"

    def reset(self) -> None:
        """Nowy kod. Wszystkie zalogowane telefony tracą dostęp."""
        self.code = "".join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))
        self._secret = secrets.token_hex(32)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with open(descriptor, "w", encoding="utf-8") as file:
            json.dump({"code": self.code, "secret": self._secret}, file)

    def token(self) -> str:
        return hmac.new(self._secret.encode(), self.code.encode(), hashlib.sha256).hexdigest()

    def valid(self, token: str | None) -> bool:
        return bool(token) and hmac.compare_digest(token.encode(), self.token().encode())

    def login(self, client: str, code: str) -> str | None:
        """Zwraca token sesji albo None. Po kilku pomyłkach urządzenie musi odczekać."""
        cleaned = "".join(c for c in code.upper() if c.isalnum())
        with self._lock:
            if self.wait_seconds(client):
                return None
            if hmac.compare_digest(cleaned.encode(), self.code.encode()):
                self._failures.pop(client, None)
                return self.token()
            count = self._failures.get(client, (0, 0.0))[0] + 1
            until = time.monotonic() + LOCK_SECONDS if count >= MAX_ATTEMPTS else 0.0
            self._failures[client] = (0 if until else count, until)
            return None

    def wait_seconds(self, client: str) -> int:
        until = self._failures.get(client, (0, 0.0))[1]
        return max(0, int(until - time.monotonic() + 0.999)) if until else 0

    def describe(self) -> dict:
        if not self.address:
            return {"url": None, "code": self.shown_code, "qr": None}
        # Kod jest po znaku #, więc przeglądarka nie wysyła go w adresie ani nie zapisuje w logach.
        code = segno.make(f"{self.url}/#kod={self.code}", error="m", micro=False)
        size = code.symbol_size(border=4)[0]
        cells = [
            f"M{x} {y}h1v1h-1z"
            for y, row in enumerate(code.matrix_iter(border=4))
            for x, dark in enumerate(row)
            if dark
        ]
        return {"url": self.url, "code": self.shown_code, "qr": {"size": size, "path": "".join(cells)}}
