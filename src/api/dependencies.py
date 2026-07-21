import secrets
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import APIKeyHeader
from sqlalchemy.ext.asyncio import AsyncSession

from src.infra.config import settings
from src.infra.db import session_factory

_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

_EXPECTED_API_KEY = settings.api_key.get_secret_value().encode("utf-8")


async def verify_api_key(key: str | None = Depends(_api_key_header)) -> None:
    if key is None or not secrets.compare_digest(key.encode("utf-8"), _EXPECTED_API_KEY):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key",
        )


async def get_session() -> AsyncIterator[AsyncSession]:
    async with session_factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


SessionDep = Annotated[AsyncSession, Depends(get_session)]
IdempotencyKeyDep = Annotated[
    str, Header(alias="Idempotency-Key", min_length=1, max_length=255)
]
