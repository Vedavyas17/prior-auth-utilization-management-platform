"""Every login can have an email address, and signing in accepts the username or the email.

The email is stored in lower case, is unique, and has a simple shape check. A username can never contain "@", so
"username or email" is never ambiguous.
Existing demo logins get <username>@demo.com. The registry log also learns the "reviewer_added" action.
"""

from alembic import op

revision = "0016"
down_revision = "0015"

SQL = """
ALTER TABLE users ADD COLUMN email text;
ALTER TABLE users ADD CONSTRAINT email_shape
    CHECK (email IS NULL OR email ~ '^[a-z0-9._%+-]+@[a-z0-9.-]+\\.[a-z]{2,}$');
CREATE UNIQUE INDEX ux_users_email ON users (email) WHERE email IS NOT NULL;
UPDATE users SET email = username || '@demo.com' WHERE username IS NOT NULL AND email IS NULL;

-- the registry log can now record that an admin added a reviewer login
ALTER TABLE registry_events DROP CONSTRAINT registry_events_action_check;
ALTER TABLE registry_events ADD CONSTRAINT registry_events_action_check CHECK (action IN (
    'facility_registered', 'physician_added', 'physician_linked', 'member_added', 'member_linked',
    'enrollment_added', 'coverage_added', 'physician_facility_approved', 'physician_approved',
    'physician_rejected', 'facility_requested', 'facility_request_approved', 'facility_request_rejected',
    'reviewer_added'));
ALTER TABLE registry_events DROP CONSTRAINT registry_events_entity_type_check;
ALTER TABLE registry_events ADD CONSTRAINT registry_events_entity_type_check CHECK (entity_type IN (
    'facility', 'physician', 'member', 'enrollment', 'coverage', 'facility_request', 'user'));
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Forward-only: this schema holds compliance data. Restore from backup instead.")
