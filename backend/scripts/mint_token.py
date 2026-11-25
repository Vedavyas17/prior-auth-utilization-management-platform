"""Local helper for Swagger / curl: print a bearer token for a seeded user WITHOUT a password. Local use only.

The token carries the user's current token_version, so it stops working once that user signs out in the UI.

    python -m scripts.mint_token --list
    python -m scripts.mint_token admin1
"""

import sys

from sqlalchemy import select

from app.config import get_settings
from app.db import make_session_factory
from app.models import User
from app.models.enums import Role
from app.security.tokens import issue_token


def main() -> None:
    if len(sys.argv) != 2 or sys.argv[1] in {"-h", "--help"}:
        sys.exit(__doc__)
    settings = get_settings()
    with make_session_factory(settings.database_url)() as session:
        if sys.argv[1] == "--list":
            rows = session.scalars(select(User).where(User.username.is_not(None)).order_by(User.role, User.username))
            print("\n".join(f"{u.username:24} {u.role:16} {u.display_name}" for u in rows))
            return
        user = session.scalar(select(User).where(User.username == sys.argv[1].lower(), User.is_active))
        if user is None:
            sys.exit(f"unknown username '{sys.argv[1]}'. Try --list")
        print(issue_token(settings, user.id, Role(user.role), version=user.token_version))


if __name__ == "__main__":
    main()
