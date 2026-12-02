"""
Password hashing and the password rules. Uses scrypt from Python's standard library, so nothing extra has to
be installed on Windows or on Vercel. Each hash records its own settings, so they can be raised later without
breaking existing passwords.
"""

import base64
import hashlib
import hmac
import secrets
from functools import cache

# OWASP's scrypt settings (N=2^15, r=8, p=3): about 32 MB of memory and a fifth of a second per check.
N, R, P = 2**15, 8, 3
MAX_MEMORY = 128 * 1024 * 1024
MIN_LENGTH = 10
MAX_LENGTH = 128
# The commonest choices that would pass the length rule. Not a full list; the length does most of the work.
TOO_COMMON = frozenset(
    {
        "1234567890",
        "12345678910",
        "0123456789",
        "password12",
        "password123",
        "password1234",
        "qwertyuiop",
        "1q2w3e4r5t",
        "abcdefghij",
        "iloveyou12",
        "welcome123",
        "admin12345",
        "changeme123",
    }
)


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, maxmem=MAX_MEMORY, dklen=32)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"scrypt${N}${R}${P}${_b64(salt)}${_b64(_scrypt(password, salt, N, R, P))}"


@cache
def _dummy() -> str:
    return hash_password(secrets.token_urlsafe(16))


def verify_password(password: str, stored: str | None) -> bool:
    """True when the password matches. Accounts without a password are checked against a dummy hash, so a
    wrong email takes as long to refuse as a wrong password."""
    if len(password) > MAX_LENGTH:
        return False
    try:
        scheme, n, r, p, salt, digest = (stored or _dummy()).split("$")
        if scheme != "scrypt":
            return False
        expected = base64.b64decode(digest)
        actual = _scrypt(password, base64.b64decode(salt), int(n), int(r), int(p))
    except ValueError:
        return False
    return stored is not None and hmac.compare_digest(actual, expected)


def problem_with(password: str, email: str) -> str | None:
    """Why this password can't be used, or None when it can. Shown to the person as-is."""
    if len(password) < MIN_LENGTH:
        return f"Use at least {MIN_LENGTH} characters."
    if len(password) > MAX_LENGTH:
        return f"Use at most {MAX_LENGTH} characters."
    if not password.strip():
        return "The password can't be only spaces."
    lowered = password.lower()
    local_part = email.lower().partition("@")[0]
    if lowered == email.lower() or (len(local_part) >= 4 and local_part in lowered):
        return "The password can't contain your email address."
    if lowered in TOO_COMMON or len(set(password)) < 4:
        return "This password is too easy to guess. Choose another."
    return None
