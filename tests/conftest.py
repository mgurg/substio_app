import contextlib
import os
import sys
from collections.abc import Generator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config as AlembicConfig
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession
from testcontainers.community.postgres import PostgresContainer

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

ADMIN_KEY = "test-admin-key"


def pytest_configure(config):
    """Set environment variables before tests are collected."""
    os.environ.setdefault("APP_ENV", "DEV")
    os.environ.setdefault("APP_URL", "http://testserver")
    os.environ.setdefault("APP_DOMAIN", "test.local")
    os.environ.setdefault("APP_ADMIN_MAIL", "admin@test.local")
    os.environ.setdefault("SLACK_WEBHOOK_URL", "http://localhost/fake-webhook")
    os.environ.setdefault("APP_SECRET_KEY", "test-secret")
    os.environ.setdefault("APP_ADMIN_KEY", ADMIN_KEY)


@pytest.fixture(scope="session")
def postgres_url_env() -> Generator[dict, None, None]:
    """Start a Postgres testcontainer and expose env vars required by the app.

    Yields a dict with env mapping to restore later.
    """
    with PostgresContainer("postgres:17-alpine") as pg:
        host = pg.get_container_host_ip()
        port = pg.get_exposed_port(5432)
        user = pg.username
        password = pg.password
        db = pg.dbname

        env = {
            "DB_USERNAME": user,
            "DB_PASSWORD": password,
            "DB_HOST": host,
            "DB_PORT": str(port),
            "DB_DATABASE": db,
            "API_KEY_RESEND": "test_dummy_key",
            "APP_ENV": "DEV",
            "APP_URL": "http://testserver",
            "APP_DOMAIN": "test.local",
            "APP_ADMIN_MAIL": "admin@test.local",
            "SLACK_WEBHOOK_URL": "http://localhost/fake-webhook",
            "APP_API_DOCS": "/openapi.json",
        }

        old_env = {k: os.environ.get(k) for k in env}
        try:
            os.environ.update(env)
            yield env
        finally:
            # Restore previous env
            for k, v in old_env.items():
                if v is None:
                    with contextlib.suppress(KeyError):
                        del os.environ[k]
                else:
                    os.environ[k] = v


@pytest.fixture(scope="session")
def apply_migrations(postgres_url_env) -> None:
    """Run Alembic migrations against the container DB."""
    from app.core.config import get_settings

    get_settings.cache_clear()  # type: ignore[attr-defined]

    alembic_ini = PROJECT_ROOT / "alembic.ini"
    cfg = AlembicConfig(str(alembic_ini))
    cfg.set_main_option("script_location", str(PROJECT_ROOT / "migrations"))
    command.upgrade(cfg, "head")


@pytest.fixture(scope="session")
def app(apply_migrations):
    from app.main import create_application

    return create_application()


@pytest.fixture()
def client(app) -> Generator[TestClient, None, None]:
    headers = {"Authorization": "Bearer " + ("a" * 31)}
    with TestClient(app, base_url="http://testserver") as c:
        c.headers.update(headers)
        yield c


@pytest.fixture()
def admin(client) -> TestClient:
    """The same API called by the admin panel; `client` stays an ordinary visitor."""
    return TestClient(client.app, base_url="http://testserver", headers={**client.headers, "X-Admin-Key": ADMIN_KEY})


@pytest.fixture
async def db_session(client) -> AsyncSession:
    # client fixture already sets up the app and DB via apply_migrations
    from app.core.database import get_db
    async for session in get_db():
        yield session
