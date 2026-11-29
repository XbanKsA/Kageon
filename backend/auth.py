"""
PIN pairing + device tokens.

Flow:
  1. Pairing is CLOSED by default. Clicking "Pair a new device" in the tray opens it for
     PAIRING_WINDOW_SECONDS (2 minutes) with a new random 4-digit PIN.
  2. The tablet sends the PIN once -> receives a long random device token. The PIN then stops working.
  3. The tablet stores the token and uses it for every later connection,
     so it stays paired even after the server restarts.

Security:
  - Outside the 2-minute window there is no PIN to guess at all.
  - Wrong PINs are counted for everyone together (not per IP): after MAX_PIN_ATTEMPTS
    pairing closes, so at most 5 guesses out of 10,000 per opened window.
  - PIN comparison is constant-time. Only SHA-256 hashes of tokens are written to disk.
"""
from __future__ import annotations

import hashlib
import json
import logging
import secrets
import threading
import time
from pathlib import Path

log = logging.getLogger("auth")


class AuthError(Exception):
    def __init__(self, reason: str, retry_after: int = 0):
        super().__init__(reason)
        self.reason = reason
        self.retry_after = retry_after


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class AuthManager:
    def __init__(self, data_dir: Path, max_attempts: int = 5, window_seconds: int = 120):
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self.pin: str | None = None              # None = pairing closed
        self.open_until = 0.0
        self._wrong = 0                          # wrong PINs in this window, from anyone
        self._file = Path(data_dir) / "paired_devices.json"
        self._lock = threading.Lock()
        self._devices: dict[str, dict] = self._load()

    # ---------- persistence ----------
    def _load(self) -> dict[str, dict]:
        try:
            if self._file.exists():
                return json.loads(self._file.read_text(encoding="utf-8"))
        except Exception as exc:  # corrupted file -> start fresh, don't crash
            log.warning("Could not read %s (%s); starting with no paired devices", self._file, exc)
        return {}

    def _save(self) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._devices, indent=2), encoding="utf-8")
        tmp.replace(self._file)

    # ---------- pairing window ----------
    def open_pairing(self, pin: str | None = None) -> str:
        """Open pairing for window_seconds with a new PIN (or the given one, for tests). Returns the PIN."""
        with self._lock:
            self.pin = pin or f"{secrets.randbelow(10_000):04d}"
            self.open_until = time.time() + self.window_seconds
            self._wrong = 0
            log.info("Pairing open for %ds", self.window_seconds)
            return self.pin

    def close_pairing(self) -> None:
        with self._lock:
            self._close()

    def _close(self) -> None:
        self.pin, self.open_until, self._wrong = None, 0.0, 0

    @property
    def pairing_open(self) -> bool:
        return self.pin is not None and time.time() < self.open_until

    def seconds_left(self) -> int:
        return max(0, int(self.open_until - time.time())) if self.pairing_open else 0

    # ---------- PIN pairing ----------
    def pair_with_pin(self, pin: str, client_ip: str, device_name: str = "tablet") -> str:
        """Validate the PIN and return a new device token. Raises AuthError."""
        now = time.time()
        with self._lock:
            if self.pin is None or now >= self.open_until:
                self._close()
                log.info("PIN attempt from %s while pairing is closed", client_ip)
                raise AuthError("pairing_closed")

            if not secrets.compare_digest(str(pin or "").strip(), self.pin):
                self._wrong += 1
                if self._wrong >= self.max_attempts:
                    self._close()
                    log.warning("Too many wrong PINs (last from %s) -> pairing closed", client_ip)
                    raise AuthError("too_many_attempts")
                log.info("Wrong PIN from %s (%d attempts left)", client_ip, self.max_attempts - self._wrong)
                raise AuthError("invalid_pin")

            # success: the PIN worked once, now it's used up
            self._close()
            token = secrets.token_urlsafe(32)
            self._devices[_hash(token)] = {
                "device_name": (device_name or "tablet")[:64],
                "paired_at": now,
                "last_seen": now,
                "last_ip": client_ip,
            }
            self._save()
            log.info("Device '%s' paired from %s", device_name, client_ip)
            return token
    # ---------- token auth ----------
    def verify_token(self, token: str | None, client_ip: str | None = None) -> bool:
        if not token:
            return False
        key = _hash(token)
        with self._lock:
            dev = self._devices.get(key)
            if not dev:
                return False
            dev["last_seen"] = time.time()
            if client_ip:
                dev["last_ip"] = client_ip
            return True

    def device_name(self, token: str) -> str:
        dev = self._devices.get(_hash(token or ""))
        return dev["device_name"] if dev else "unknown"

    def revoke_all(self) -> int:
        with self._lock:
            n = len(self._devices)
            self._devices = {}
            self._save()
            return n

    def paired_devices(self) -> list[dict]:
        return [dict(v) for v in self._devices.values()]
