"""Real sign-in: usernames, password hashes, lockout, and server-side sign-out.

* users.username / password_hash: only people who sign in to a portal have them (members have no portal)
* failed_logins / locked_until: five wrong passwords lock the account for 15 minutes
* token_version: signing out bumps it, so every token issued before is rejected (the token cannot be replayed)
* facility_requests: the applicant chooses the first login's username and password up front (stored hashed)
"""

from alembic import op

revision = "0009"
down_revision = "0008"

SQL = """
ALTER TABLE users
    ADD COLUMN username       text,
    ADD COLUMN password_hash  text,
    ADD COLUMN failed_logins  integer NOT NULL DEFAULT 0,
    ADD COLUMN locked_until   timestamptz,
    ADD COLUMN token_version  integer NOT NULL DEFAULT 0;
ALTER TABLE users ADD CONSTRAINT username_shape
    CHECK (username IS NULL OR username ~ '^[a-z0-9][a-z0-9._-]{2,29}$');
ALTER TABLE users ADD CONSTRAINT username_and_password_together
    CHECK ((username IS NULL) = (password_hash IS NULL));
CREATE UNIQUE INDEX ux_users_username ON users (username) WHERE username IS NOT NULL;

ALTER TABLE facility_requests
    ADD COLUMN username      text,
    ADD COLUMN password_hash text;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Forward-only: this schema holds compliance data. Restore from backup instead.")
