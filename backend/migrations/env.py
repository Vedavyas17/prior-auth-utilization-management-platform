from alembic import context
from sqlalchemy import create_engine

from app.config import get_settings

# Tests hand us an open connection; the CLI builds its own from settings (or `-x url=...`).
connection = context.config.attributes.get("connection")
if connection is None:
    url = context.get_x_argument(as_dictionary=True).get("url") or get_settings().database_url
    connection = create_engine(url).connect()

context.configure(connection=connection, target_metadata=None)
with context.begin_transaction():
    context.run_migrations()
connection.commit()
