from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

from src.api.v1.router import router
from src.domain.exceptions import DomainError
from src.infra.db import engine

PG_LOCK_NOT_AVAILABLE = "55P03"
PG_NUMERIC_VALUE_OUT_OF_RANGE = "22003"


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield
    await engine.dispose()


def create_app() -> FastAPI:
    app = FastAPI(
        title="Wallet API",
        version="0.0.1",
        description=(
            "Balance service built on a Snapshot + Ledger schema. Monetary "
            "values are stored as NUMERIC(19,4) and returned as strings."
        ),
        lifespan=lifespan,
    )

    @app.exception_handler(DomainError)
    async def domain_error_handler(_: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    def busy_response() -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content={"detail": "Service is busy, please retry"},
            headers={"Retry-After": "1"},
        )

    @app.exception_handler(PoolTimeoutError)
    async def pool_timeout_handler(_: Request, __: PoolTimeoutError) -> JSONResponse:
        return busy_response()

    @app.exception_handler(DBAPIError)
    async def dbapi_error_handler(_: Request, exc: DBAPIError) -> JSONResponse:
        sqlstate = getattr(exc.orig, "sqlstate", None)

        if sqlstate == PG_LOCK_NOT_AVAILABLE:
            return busy_response()

        if sqlstate == PG_NUMERIC_VALUE_OUT_OF_RANGE:
            # Сумма перевода проходит валидацию по NUMERIC(19,4), а вот баланс
            # получателя после зачисления может из этого диапазона выйти. Это
            # отказ по вине запроса, а не поломка сервиса, - 422, а не 500.
            return JSONResponse(
                status_code=422,
                content={"detail": "Amount exceeds the supported balance range"},
            )

        raise exc

    app.include_router(router)

    @app.get("/health", include_in_schema=False)
    async def health() -> JSONResponse:
        try:
            async with engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
        except Exception:
            return JSONResponse(
                status_code=503, content={"status": "database unavailable"}
            )
        return JSONResponse(status_code=200, content={"status": "ok"})

    return app


app = create_app()
