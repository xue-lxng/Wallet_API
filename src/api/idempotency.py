import enum
import functools
import hashlib
import json
import uuid
from collections.abc import Awaitable, Callable
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.domain.exceptions import IdempotencyConflictError
from src.infra.models import IdempotencyKey

_PENDING_STATUS = 0

PG_UNIQUE_VIOLATION = "23505"


def _canonical(value: Any) -> str:
    """Приводит значение к виду, одинаковому для эквивалентных запросов."""
    if isinstance(value, Decimal):
        # "100", "100.0" и "100.0000" - одна и та же сумма, и повтор запроса с
        # другим написанием обязан воспроизвести ответ, а не получить 409.
        # Сериализация Decimal сохраняет хвостовые нули, поэтому нормализуем.
        normalized = value.normalize()
        exponent = normalized.as_tuple().exponent
        if isinstance(exponent, int) and exponent > 0:
            # normalize() схлопывает 100 в 1E+2 - разворачиваем обратно.
            normalized = normalized.quantize(Decimal(1))
        return format(normalized, "f")
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, enum.Enum):
        return _canonical(value.value)
    # Лучше 500 на новом поле, чем отпечаток, молча игнорирующий его значение.
    raise TypeError(f"no canonical form for {type(value).__name__}")


def _request_fingerprint(request: Request, kwargs: dict[str, Any]) -> str:
    body = {
        name: value.model_dump(mode="python")
        for name, value in kwargs.items()
        if isinstance(value, BaseModel)
    }
    canonical = json.dumps(
        {"method": request.method, "path": request.url.path, "body": body},
        sort_keys=True,
        separators=(",", ":"),
        default=_canonical,
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def idempotent(status_code: int = 200) -> Callable:
    """Делает write-эндпоинт идемпотентным и владеет единственным commit().

    Зависимость (Depends) здесь не подходит: она выполняется до хендлера и не
    видит его результат, поэтому не может записать response_body.

    Ключ вставляется в ТОЙ ЖЕ транзакции, что и движение денег, и коммитится
    один раз вместе с ним. Если коммитить ключ заранее, падение или откат
    навсегда сжигают ключ - пополнение, которое нельзя повторить. Здесь ошибка
    откатывает и вставку ключа, поэтому клиент может безопасно повторить запрос.

    Конкурентность отдана Postgres: дубликат блокируется на первичном ключе до
    коммита оригинала и только потом получает IntegrityError - то есть
    сохранённый ответ гарантированно полный."""

    def decorator(handler: Callable[..., Awaitable[BaseModel]]) -> Callable:
        @functools.wraps(handler)
        async def wrapper(*args: Any, **kwargs: Any) -> JSONResponse:
            session: AsyncSession = kwargs["session"]
            key: str = kwargs["idempotency_key"]
            request: Request = kwargs["request"]

            fingerprint = _request_fingerprint(request, kwargs)

            key_row = IdempotencyKey(
                key=key,
                request_hash=fingerprint,
                status_code=_PENDING_STATUS,
                response_body={},
            )
            session.add(key_row)

            try:
                await session.flush()
            except IntegrityError as exc:
                if getattr(exc.orig, "sqlstate", None) != PG_UNIQUE_VIOLATION:
                    raise
                await session.rollback()
                stored = (
                    await session.execute(
                        select(IdempotencyKey).where(IdempotencyKey.key == key)
                    )
                ).scalar_one()

                if stored.request_hash != fingerprint:
                    raise IdempotencyConflictError(key) from None

                return JSONResponse(
                    status_code=stored.status_code, content=stored.response_body
                )

            result = await handler(*args, **kwargs)

            payload = result.model_dump(mode="json")

            key_row.status_code = status_code
            key_row.response_body = payload

            await session.commit()

            return JSONResponse(status_code=status_code, content=payload)

        return wrapper

    return decorator
