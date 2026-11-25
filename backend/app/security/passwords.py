"""Password hashing with the standard library's scrypt (memory-hard; no extra dependency).

Stored as `scrypt$<n>$<r>$<p>$<salt>$<hash>` so the cost can be raised later without a migration: old hashes keep
verifying with the parameters written into them.
"""

import base64
import hashlib
import hmac
import os
from functools import lru_cache

from app.constants import SCRYPT_N, SCRYPT_P, SCRYPT_R


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode()


def hash_password(password: str, *, salt: bytes | None = None) -> str:
    salt = salt or os.urandom(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=32)
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str | None) -> bool:
    """Constant-time. A missing hash still costs one scrypt run so 'no such user' and 'wrong password' take as long."""
    if not stored:
        hash_password(password)
        return False
    try:
        _, n, r, p, salt, expected = stored.split("$")
        digest = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(digest, base64.b64decode(expected))
    except (ValueError, TypeError):
        return False


@lru_cache(maxsize=4)
def demo_hash(password: str) -> str:
    """One hash shared by every seeded demo user (seeding must stay fast). Never used for real accounts."""
    return hash_password(password)
