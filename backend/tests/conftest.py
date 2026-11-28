import os
from pathlib import Path

import pytest
from dotenv import dotenv_values
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app

ROOT_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"

# Nothing listens here, so tests never touch a real database by accident.
UNREACHABLE_DATABASE_URL = "postgresql+psycopg://nobody:nothing@127.0.0.1:1/none"


def make_settings(**overrides) -> Settings:
    values = {
        "app_env": "test",
        "database_url": UNREACHABLE_DATABASE_URL,
        "log_level": "WARNING",
        # Tests run background jobs explicitly (ai_jobs.run_pending) instead of a thread.
        "ai_worker_enabled": False,
    }
    values.update(overrides)
    # _env_file=None: tests must not pick up a developer's .env.
    return Settings(_env_file=None, **values)


@pytest.fixture
def settings() -> Settings:
    return make_settings()


@pytest.fixture
def app(settings):
    return create_app(settings)


@pytest.fixture
def client(app):
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


def _test_database_url() -> str | None:
    return os.environ.get("TEST_DATABASE_URL") or dotenv_values(ROOT_ENV_FILE).get(
        "TEST_DATABASE_URL"
    )


@pytest.fixture
def test_database_url() -> str:
    url = _test_database_url()
    if not url:
        pytest.skip("TEST_DATABASE_URL is not set; start PostgreSQL to run database tests")
    return url


# ---------------------------------------------------------------------------
# Database-backed API tests (PostgreSQL test database, migrated once per run).
# Each test builds its own Facility, so no table is ever truncated.
# ---------------------------------------------------------------------------


@pytest.fixture(scope="session")
def db_engine():
    url = _test_database_url()
    if not url:
        pytest.skip("TEST_DATABASE_URL is not set; start PostgreSQL to run database tests")
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine

    backend_dir = Path(__file__).resolve().parents[1]
    config = Config(str(backend_dir / "alembic.ini"))
    config.set_main_option("script_location", str(backend_dir / "alembic"))
    config.attributes["database_url"] = url
    config.attributes["configure_logger"] = False
    command.upgrade(config, "head")
    engine = create_engine(url, connect_args={"connect_timeout": 5})
    yield engine
    engine.dispose()


@pytest.fixture
def db(db_engine):
    from sqlalchemy.orm import sessionmaker

    session = sessionmaker(bind=db_engine, expire_on_commit=False)()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def db_settings(db_engine) -> Settings:
    return make_settings(database_url=db_engine.url.render_as_string(hide_password=False))


@pytest.fixture
def db_app(db_engine, db_settings):
    from sqlalchemy.orm import sessionmaker

    from app.core.config import get_settings
    from app.db.session import get_db, get_engine

    application = create_app(db_settings)
    factory = sessionmaker(bind=db_engine, expire_on_commit=False)

    def override_db():
        with factory() as session:
            yield session

    application.dependency_overrides[get_db] = override_db
    application.dependency_overrides[get_engine] = lambda: db_engine
    application.dependency_overrides[get_settings] = lambda: db_settings
    return application


@pytest.fixture
def facility(db):
    from tests.factories import make_facility

    return make_facility(db)


@pytest.fixture
def make_client(db_app):
    """make_client() -> anonymous client; make_client(user) -> client signed in as user."""
    from tests.factories import PASSWORD

    clients = []

    def _make(user=None):
        test_client = TestClient(
            db_app,
            raise_server_exceptions=False,
            headers={"X-Requested-With": "medidesk"},
        )
        test_client.__enter__()
        clients.append(test_client)
        if user is not None:
            response = test_client.post(
                "/api/v1/auth/login", json={"username": user.username, "password": PASSWORD}
            )
            assert response.status_code == 200, response.text
        return test_client

    yield _make
    for test_client in clients:
        test_client.__exit__(None, None, None)
