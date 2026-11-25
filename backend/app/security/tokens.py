"""Token handling for the (faked) identity service: a signed JWT carrying `sub` (user id) and `role`.

In production verification would use the identity service's public keys (JWKS / RS256). Only `verify_token`
changes; everything downstream consumes a Principal.
"""

import uuid
from datetime import timedelta

import jwt

from app.clock import Clock
from app.config import Settings
from app.constants import TOKEN_TTL
from app.errors import UnauthenticatedError
from app.models.enums import Role


def issue_token(
    settings: Settings, user_id: uuid.UUID, role: Role, *, ttl: timedelta = TOKEN_TTL, version: int = 0
) -> str:
    """`ver` must equal the user's current token_version: signing out bumps it, which kills every older token."""
    now = Clock().now()
    claims = {
        "sub": str(user_id),
        "role": role.value,
        "ver": version,
        "iss": settings.jwt_issuer,
        "iat": now,
        "exp": now + ttl,
    }
    return jwt.encode(claims, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def verify_token(settings: Settings, token: str) -> tuple[uuid.UUID, str, int]:
    """Returns (user_id, role claim, token version). Raises UnauthenticatedError, never saying why."""
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            issuer=settings.jwt_issuer,
            options={"require": ["sub", "role", "exp", "iss"]},
        )
        return uuid.UUID(claims["sub"]), str(claims["role"]), int(claims.get("ver", 0))
    except (jwt.PyJWTError, ValueError, KeyError):
        raise UnauthenticatedError("Missing, invalid or expired token.") from None
