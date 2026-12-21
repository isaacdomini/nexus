from __future__ import annotations

import os
from collections.abc import AsyncGenerator

import httpx
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

# Force fast deterministic embeddings and test secrets before importing app
os.environ["EMBEDDING_MODE"] = "hash"
os.environ["NEXUS_ADMIN_PASSWORD"] = "test-admin-pass"
os.environ["NEXUS_SESSION_SECRET"] = "test-session-secret-key"

from nexus.config import get_settings
from nexus.db import build_engine, get_db, init_db
from nexus.embeddings import EmbeddingService, set_embedding_service
from nexus.main import create_app


@pytest_asyncio.fixture
async def app_with_db(tmp_path):
    get_settings.cache_clear()
    db_file = tmp_path / "test.db"
    eng = build_engine(f"sqlite+aiosqlite:///{db_file}")
    await init_db(eng)
    session_factory = async_sessionmaker(eng, expire_on_commit=False, class_=AsyncSession)

    set_embedding_service(EmbeddingService(mode="hash"))
    app = create_app(use_lifespan=False)

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    yield app
    await eng.dispose()


@pytest_asyncio.fixture
async def client(app_with_db) -> AsyncGenerator[AsyncClient, None]:
    transport = ASGITransport(app=app_with_db)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac


@pytest_asyncio.fixture
async def admin_client(client: AsyncClient) -> AsyncClient:
    resp = await client.post("/api/auth/login", json={"password": "test-admin-pass"})
    assert resp.status_code == 200
    return client
