import os
import subprocess
import uuid
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.api.dependencies import get_session
from src.infra.config import settings
from src.main import create_app

API_KEY = settings.api_key.get_secret_value()
AUTH = {"X-API-Key": API_KEY}

# Приложению эта переменная не нужна, поэтому она опциональна в настройках.
# Интеграционным тестам — нужна, и лучше сказать об этом прямо, чем упасть
# глубже с невнятным "NoneType is not a valid URL".
TEST_DATABASE_URL = settings.test_database_url
if TEST_DATABASE_URL is None:
    raise RuntimeError(
        "TEST_DATABASE_URL не задан — интеграционные тесты запускать негде. "
        "В docker-compose он выставлен; локально задайте его в .env."
    )


@pytest.fixture(scope="session")
def _migrated_database() -> None:
    env = {**os.environ, "ALEMBIC_DATABASE_URL": TEST_DATABASE_URL}
    subprocess.run(["alembic", "downgrade", "base"], env=env, check=False)
    subprocess.run(["alembic", "upgrade", "head"], env=env, check=True)


@pytest_asyncio.fixture(scope="session")
async def engine(_migrated_database):
    engine = create_async_engine(TEST_DATABASE_URL, pool_size=5)
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def clean_tables(engine) -> AsyncIterator[None]:
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "TRUNCATE transactions, wallets, idempotency_keys "
                "RESTART IDENTITY CASCADE"
            )
        )
    yield


@pytest_asyncio.fixture
async def client(engine, clean_tables) -> AsyncIterator[AsyncClient]:
    session_factory = async_sessionmaker(
        engine, class_=AsyncSession, expire_on_commit=False
    )

    async def override_get_session() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise

    app = create_app()
    app.dependency_overrides[get_session] = override_get_session

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        yield ac


@pytest_asyncio.fixture
async def db(engine) -> AsyncIterator[AsyncSession]:
    session_factory = async_sessionmaker(
        engine, class_=AsyncSession, expire_on_commit=False
    )
    async with session_factory() as session:
        yield session


async def make_wallet(client: AsyncClient, balance: str | None = None) -> str:
    resp = await client.post(
        "/api/v1/wallets",
        headers={**AUTH, "Idempotency-Key": f"create-{uuid.uuid4()}"},
    )
    assert resp.status_code == 201, resp.text
    wallet_id = resp.json()["id"]
    if balance is not None:
        resp = await client.post(
            f"/api/v1/wallets/{wallet_id}/deposit",
            headers={**AUTH, "Idempotency-Key": f"seed-{wallet_id}"},
            json={"amount": balance},
        )
        assert resp.status_code == 200, resp.text
    return wallet_id
