"""One-time codes (RFC 6238, as authenticator apps show them) that approve an upload from anywhere.

The person sets the secret up once in a terminal; the model never sees it. A code works once, and five wrong
codes lock approval for 15 minutes.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import struct
import time
from pathlib import Path

KEY_FILE = Path.home() / ".gira-x1-upload.key"
STATE_FILE = Path.home() / ".gira-x1-upload.state"
STEP, DIGITS, MAX_FAILURES, LOCK_SECONDS = 30, 6, 5, 900


class CodeError(RuntimeError):
    pass


def code_at(secret: str, counter: int, digits: int = DIGITS) -> str:
    mac = hmac.new(base64.b32decode(secret), struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = mac[-1] & 0x0F
    number = struct.unpack(">I", mac[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(number % 10 ** digits).zfill(digits)


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii")


def uri(secret: str) -> str:
    return f"otpauth://totp/Gira%20X1%20Upload?secret={secret}&issuer=Gira-X1-MCP"


def configured() -> bool:
    return KEY_FILE.is_file()


def save_secret(secret: str) -> None:
    KEY_FILE.write_text(secret + "\n", encoding="ascii")
    STATE_FILE.unlink(missing_ok=True)


def matching_step(secret: str, code: str, now: float) -> int | None:
    """The time step the code belongs to (one step of clock difference is tolerated)."""
    current = int(now // STEP)
    for step in (current - 1, current, current + 1):
        if hmac.compare_digest(code_at(secret, step).encode(), code.encode()):
            return step
    return None


def accept(code: str, now: float | None = None) -> None:
    """Use up a code, or raise CodeError."""
    now = time.time() if now is None else now
    try:
        secret = KEY_FILE.read_text(encoding="ascii").strip()
    except OSError:
        raise CodeError("No one-time code is set up. The user runs: python x1_upload.py --setup-code") from None
    try:
        state = json.loads(STATE_FILE.read_text(encoding="ascii"))
    except FileNotFoundError:
        state = {}
    if now < state.get("locked_until", 0):
        raise CodeError("Too many wrong codes. Approval is locked for up to 15 minutes.")
    step = matching_step(secret, code.replace(" ", ""), now)
    if step is None or step <= state.get("last_step", 0):
        state["failures"] = state.get("failures", 0) + 1
        if state["failures"] >= MAX_FAILURES:
            state.update(failures=0, locked_until=now + LOCK_SECONDS)
        STATE_FILE.write_text(json.dumps(state), encoding="ascii")
        raise CodeError("Wrong or already used code. Nothing sent.")
    STATE_FILE.write_text(json.dumps({"last_step": step}), encoding="ascii")
