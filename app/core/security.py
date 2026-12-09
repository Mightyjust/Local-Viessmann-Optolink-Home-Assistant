"""Local API token handling. The token is never logged and never stored in the repository."""
from __future__ import annotations

import os
import secrets
from pathlib import Path


MIN_TOKEN_LEN = 16
MAX_TOKEN_LEN = 128


def validate_token(token: str) -> str | None:
    """Return a human-readable problem or None if the token is acceptable."""
    if not (MIN_TOKEN_LEN <= len(token) <= MAX_TOKEN_LEN):
        return f"Der Token muss {MIN_TOKEN_LEN} bis {MAX_TOKEN_LEN} Zeichen lang sein."
    if not token.isascii() or not token.isprintable() or any(c.isspace() for c in token):
        return "Der Token darf nur sichtbare ASCII-Zeichen ohne Leerzeichen enthalten."
    return None


def write_token(path: Path, token: str) -> None:
    """Atomically replace the token file (mode 600)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(token + "\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def generate_token() -> str:
    return secrets.token_urlsafe(32)


def load_or_create_token(path: Path) -> str:
    """Read the token file or create it (mode 600) with a random token on first start."""
    if path.exists():
        token = path.read_text(encoding="utf-8").strip()
        if len(token) >= 16:
            return token
    token = generate_token()
    write_token(path, token)
    return token


def token_matches(expected: str, supplied: str | None) -> bool:
    if not supplied:
        return False
    return secrets.compare_digest(expected.encode(), supplied.encode())
