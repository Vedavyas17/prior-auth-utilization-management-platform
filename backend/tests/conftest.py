import os
import tempfile
from collections.abc import Iterator
from datetime import UTC, date, datetime

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.api.deps import get_clock
from app.clock import Clock
from app.config import Settings
from app.main import create_app
from app.models.enums import Role
from app.security.tokens import issue_token
from app.seed.showcase import Seeded, seed_reference_data

ADMIN_URL = os.environ.get("PA_TEST_ADMIN_URL", "postgresql+psycopg://postgres:postgres@localhost:5432/postgres")
TEST_DB = "prior_auth_test"
TEST_URL = ADMIN_URL.rsplit("/", 1)[0] + f"/{TEST_DB}"

# A fixed instant: 2026-11-25 15:00 UTC. It is already 2026-11-25 05:00 in Honolulu and 10:00 in Phoenix/Portland.
NOW = datetime(2026, 11, 25, 15, 0, tzinfo=UTC)
TODAY = date(2026, 11, 25)


class FixedClock(Clock):
    def __init__(self, now: datetime = NOW):
        self._now = now

    def now(self) -> datetime:
        return self._now


@pytest.fixture(scope="session")
def settings() -> Settings:
    # fax_auto_dispatch off: tests drive the dispatcher explicitly so every delivery state can be asserted.
    return Settings(
        database_url=TEST_URL, storage_dir=tempfile.mkdtemp(prefix="pa-test-docs-"), fax_auto_dispatch=False
    )


def create_migrated_database(name: str):
    """Fresh database built by the real migration, so triggers and CHECK constraints are part of what we test."""
    admin = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
        conn.execute(text(f"CREATE DATABASE {name}"))
    engine = create_engine(ADMIN_URL.rsplit("/", 1)[0] + f"/{name}")
    cfg = Config("alembic.ini")
    with engine.connect() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")
    return engine


@pytest.fixture(scope="session")
def engine():
    engine = create_migrated_database(TEST_DB)
    yield engine
    engine.dispose()


@pytest.fixture
def connection(engine) -> Iterator:
    """Each test runs in an outer transaction that is rolled back; app commits become savepoint releases."""
    with engine.connect() as conn:
        outer = conn.begin()
        yield conn
        outer.rollback()


@pytest.fixture
def session_factory(connection):
    return sessionmaker(bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False)


@pytest.fixture
def db(session_factory) -> Iterator[Session]:
    with session_factory() as session:
        yield session


@pytest.fixture
def seeded(db) -> Seeded:
    data = seed_reference_data(db, TODAY)
    db.commit()
    return data


@pytest.fixture
def client(settings, session_factory, seeded) -> Iterator[TestClient]:
    app = create_app(settings, session_factory)
    app.dependency_overrides[get_clock] = lambda: FixedClock()
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


@pytest.fixture
def auth(settings, seeded):
    def _headers(user_key: str) -> dict[str, str]:
        user = seeded.users[user_key]
        return {"Authorization": f"Bearer {issue_token(settings, user.id, Role(user.role))}"}

    return _headers
