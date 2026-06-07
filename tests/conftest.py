import os
import sys
import uuid

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import asyncio
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.base import DATABASE_URL, Base, get_db
from app.main import app


def make_email():
    return f"{uuid.uuid4()}@test.com"

TEST_EMAIL = make_email()  # stable within one run, unique across runs
TEST_PASSWORD = "strongpassword123"

async def register_and_login(client: AsyncClient, email: str = TEST_EMAIL) -> str:
    await client.post("/api/auth/register", json={"email": email, "password": TEST_PASSWORD})
    response = await client.post("/api/auth/login", json={"email": email, "password": TEST_PASSWORD})
    return response.json()["access_token"]

@pytest_asyncio.fixture(autouse=True)
async def reset_state():
    """Clear shared singletons between tests."""
    import app.state as state_mod
    from app import main as app_main
    from app.middleware import rate_limit
    # Replace the singleton with a fresh RunStore bound to the current loop
    try:
        state_mod.run_store = state_mod.RunStore()
    except Exception:
        # if RunStore isn't available for some reason, fall back to clearing
        if hasattr(state_mod, "run_store"):
            state_mod.run_store._runs.clear()

    # reset redis client references before test
    if hasattr(rate_limit, "_redis_client"):
        rate_limit._redis_client = None
    if hasattr(app_main, "redis_client"):
        try:
            app_main.redis_client = None
        except Exception:
            pass

    yield

    # After test: cancel any leftover tasks and replace run_store again
    try:
        pending = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
        for t in pending:
            t.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
    except Exception:
        pass

    try:
        state_mod.run_store = state_mod.RunStore()
    except Exception:
        if hasattr(state_mod, "run_store"):
            state_mod.run_store._runs.clear()

    if hasattr(rate_limit, "_redis_client"):
        rate_limit._redis_client = None
    if hasattr(app_main, "redis_client"):
        try:
            app_main.redis_client = None
        except Exception:
            pass


@pytest.fixture
def event_loop():
    """Create a fresh event loop for each test to avoid cross-test leakage."""
    loop = asyncio.new_event_loop()
    yield loop
    try:
        loop.run_until_complete(loop.shutdown_asyncgens())
    finally:
        loop.close()


@pytest_asyncio.fixture(autouse=True)
async def mock_redis():
    from unittest.mock import MagicMock
    mock_client = MagicMock()
    mock_client.incr = AsyncMock(return_value=1)
    mock_client.expire = AsyncMock(return_value=True)
    mock_client.ttl = AsyncMock(return_value=60)

    with patch("app.middleware.rate_limit.get_redis_client", return_value=mock_client):
        yield mock_client


@pytest_asyncio.fixture
async def client():
    engine = create_async_engine(DATABASE_URL, future=True)
    TestSessionLocal = async_sessionmaker(bind=engine, expire_on_commit=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async def override_get_db():
        async with TestSessionLocal() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    # Ensure any direct AsyncSessionLocal usages in app code use the test session
    from app.db import base as base_mod
    base_mod.AsyncSessionLocal = TestSessionLocal

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        yield ac

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)

    await engine.dispose()
    app.dependency_overrides.clear()
