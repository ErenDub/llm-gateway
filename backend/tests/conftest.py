"""Shared database fixtures for the test suite.

Tests run against a dedicated Postgres database (TEST_DATABASE_URL). The schema is
rebuilt once per session; each test runs inside an outer transaction that is rolled
back afterwards, so tests never see each other's data.
"""

import os
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import openai
import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.catalog import load_catalog
from app.config import Settings, get_settings
from app.db import ApiKey, Base
from app.db.session import get_session, get_session_factory
from app.main import create_app
from app.providers.registry import build_registry
from app.routing import FaultInjector, Router
from app.services.api_keys import create_key
from tests.helpers import CreateApiKey

DEFAULT_TEST_DATABASE_URL = "postgresql+asyncpg://gateway:gateway@localhost:5432/gateway_test"
TEST_ADMIN_TOKEN = "test-admin-token"
TEST_KEY_PEPPER = "test-pepper"
TEST_CATALOG_PATH = Path(__file__).parent / "fixtures" / "catalog.yaml"
TEST_UPSTREAM_KEY = "test-upstream-key"
TEST_UPSTREAM_BASE_URL = "https://upstream.test/v1"


@pytest.fixture(scope="session")
def test_settings() -> Settings:
    """Settings for tests: fixed secrets and the dedicated test database."""
    return Settings(
        admin_token=SecretStr(TEST_ADMIN_TOKEN),
        key_pepper=SecretStr(TEST_KEY_PEPPER),
        database_url=os.environ.get("TEST_DATABASE_URL", DEFAULT_TEST_DATABASE_URL),
        catalog_path=TEST_CATALOG_PATH,
        kodikrouter_api_key=SecretStr(TEST_UPSTREAM_KEY),
        kodikrouter_base_url=TEST_UPSTREAM_BASE_URL,
        faults="",  # a FAULTS value in .env must not leak into tests
    )


async def _ensure_database_exists(url: URL) -> None:
    """Create the target database via the "postgres" maintenance DB if it is missing."""
    maintenance = create_async_engine(
        url.set(database="postgres"), poolclass=NullPool, isolation_level="AUTOCOMMIT"
    )
    try:
        async with maintenance.connect() as conn:
            exists = await conn.scalar(
                text("SELECT 1 FROM pg_database WHERE datname = :name"),
                {"name": url.database},
            )
            if not exists:
                quoted = conn.dialect.identifier_preparer.quote(str(url.database))
                await conn.execute(text(f"CREATE DATABASE {quoted}"))
    finally:
        await maintenance.dispose()


@pytest_asyncio.fixture(scope="session")
async def engine(test_settings: Settings) -> AsyncIterator[AsyncEngine]:
    """Async engine for the test database with a freshly created schema."""
    url = make_url(test_settings.database_url)
    await _ensure_database_exists(url)

    test_engine = create_async_engine(url, poolclass=NullPool)
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield test_engine
    await test_engine.dispose()


@pytest_asyncio.fixture
async def db_session(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    """Session inside an outer transaction that is rolled back after the test.

    join_transaction_mode="create_savepoint" makes session.commit() release a
    SAVEPOINT instead of committing the outer transaction.
    """
    async with engine.connect() as conn:
        outer = await conn.begin()
        # expire_on_commit=False mirrors app.db.session.SessionLocal.
        session = AsyncSession(
            bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False
        )
        try:
            yield session
        finally:
            await session.close()
            await outer.rollback()


@pytest_asyncio.fixture
async def app(db_session: AsyncSession, test_settings: Settings) -> AsyncIterator[FastAPI]:
    """App wired to the transactional test session, settings, catalog and providers.

    ASGITransport does not run the lifespan, so the catalog, provider registry, fault
    injector and router are set up here instead (the registry is closed after the test).
    Running the real lifespan (e.g. asgi-lifespan) would read get_settings() directly,
    bypassing the test_settings override, and dispose the global DB engine per test.
    """

    async def _override_session() -> AsyncIterator[AsyncSession]:
        yield db_session

    # New sessions on the same connection stay inside the rolled-back transaction.
    session_factory = async_sessionmaker(
        bind=db_session.bind, join_transaction_mode="create_savepoint", expire_on_commit=False
    )

    application = create_app()
    application.dependency_overrides[get_session] = _override_session
    application.dependency_overrides[get_session_factory] = lambda: session_factory
    application.dependency_overrides[get_settings] = lambda: test_settings
    application.state.catalog = load_catalog(test_settings.catalog_path)
    application.state.providers = build_registry(test_settings)
    application.state.faults = FaultInjector()
    application.state.router = Router(
        application.state.catalog, application.state.providers, application.state.faults
    )
    try:
        yield application
    finally:
        await application.state.providers.aclose_all()


@pytest_asyncio.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    """HTTP client calling the app in-process; app exceptions become 500 responses."""
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.fixture
def admin_headers() -> dict[str, str]:
    """Authorization header carrying the test admin token."""
    return {"Authorization": f"Bearer {TEST_ADMIN_TOKEN}"}


@pytest.fixture
def create_api_key(db_session: AsyncSession, test_settings: Settings) -> CreateApiKey:
    """Factory persisting an API key in the test session; returns (model, plain_key)."""
    pepper = test_settings.key_pepper.get_secret_value()

    async def _create(name: str = "test-key") -> tuple[ApiKey, str]:
        return await create_key(db_session, name, pepper)

    return _create


@pytest_asyncio.fixture
async def api_key(create_api_key: CreateApiKey) -> str:
    """Plain text of a freshly persisted API key."""
    _, plain = await create_api_key()
    return plain


@pytest_asyncio.fixture
async def sdk(app: FastAPI, api_key: str) -> AsyncIterator[openai.AsyncOpenAI]:
    """Official OpenAI SDK client talking to the app in-process."""
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http_client:
        # max_retries=0: the SDK retries 429/5xx itself by default, which would hide
        # what the gateway actually returned (and repeat the request against it).
        yield openai.AsyncOpenAI(
            base_url="http://test/v1",
            api_key=api_key,
            max_retries=0,
            # openai is typed for httpx2 but accepts an httpx client at runtime.
            http_client=http_client,  # type: ignore[arg-type]
        )
