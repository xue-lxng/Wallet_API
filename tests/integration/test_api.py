import uuid
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from src.infra.models import Transaction, Wallet
from tests.integration.conftest import AUTH, make_wallet


async def test_requires_api_key(client):
    resp = await client.post("/api/v1/wallets")
    assert resp.status_code == 401
    assert resp.json()["detail"] == "Invalid or missing API key"


async def test_wrong_api_key_rejected(client):
    resp = await client.post("/api/v1/wallets", headers={"X-API-Key": "nope"})
    assert resp.status_code == 401


@pytest.mark.parametrize("raw_key", [b"na\xefve", b"\xff\xfe", b"\x80" * 64])
async def test_non_ascii_api_key_is_401_not_500(client, raw_key):
    # Заголовок передаётся байтами: Starlette декодирует их через latin-1, и в
    # verify_api_key приходит строка с не-ASCII символами. compare_digest на
    # str в таком случае бросает TypeError, из-за чего сервис отвечал 500 —
    # то есть кто угодно, без аутентификации, мог вызвать в нём исключение.
    resp = await client.post("/api/v1/wallets", headers={"X-API-Key": raw_key})
    assert resp.status_code == 401


async def test_create_wallet_starts_at_zero(client):
    resp = await client.post(
        "/api/v1/wallets", headers={**AUTH, "Idempotency-Key": "new-1"}
    )
    assert resp.status_code == 201
    body = resp.json()
    # Деньги уходят строкой, никогда не float.
    assert body["cached_balance"] == "0.0000"


async def test_repeated_create_returns_the_same_wallet(client, db):
    # Ретрай создания по таймауту не должен плодить осиротевшие кошельки.
    headers = {**AUTH, "Idempotency-Key": "new-2"}

    first = await client.post("/api/v1/wallets", headers=headers)
    second = await client.post("/api/v1/wallets", headers=headers)

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json() == second.json()

    count = await db.scalar(select(func.count()).select_from(Wallet))
    assert count == 1


async def test_deposit_and_history(client):
    wallet = await make_wallet(client, balance="10.5000")

    resp = await client.get(f"/api/v1/wallets/{wallet}", headers=AUTH)
    assert resp.status_code == 200
    body = resp.json()
    assert body["cached_balance"] == "10.5000"
    assert len(body["transactions"]) == 1
    assert body["transactions"][0]["operation_type"] == "DEPOSIT"
    assert body["transactions"][0]["correlation_id"] is None


async def test_transfer_writes_two_linked_legs(client, db):
    sender = await make_wallet(client, balance="300.0000")
    receiver = await make_wallet(client)

    resp = await client.post(
        "/api/v1/transfers",
        headers={**AUTH, "Idempotency-Key": "t-1"},
        json={"from_wallet_id": sender, "to_wallet_id": receiver, "amount": "120.5000"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["from_balance"] == "179.5000"
    assert body["to_balance"] == "120.5000"

    legs = (
        (
            await db.execute(
                select(Transaction).where(
                    Transaction.correlation_id == uuid.UUID(body["correlation_id"])
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(legs) == 2
    # Списание хранится отрицательной суммой, поэтому сумма леджера по кошельку
    # воспроизводит его снапшот-баланс.
    assert sorted(leg.amount for leg in legs) == [
        Decimal("-120.5000"),
        Decimal("120.5000"),
    ]


async def test_insufficient_funds_is_422(client):
    sender = await make_wallet(client, balance="10.0000")
    receiver = await make_wallet(client)

    resp = await client.post(
        "/api/v1/transfers",
        headers={**AUTH, "Idempotency-Key": "poor-1"},
        json={"from_wallet_id": sender, "to_wallet_id": receiver, "amount": "99.0000"},
    )
    assert resp.status_code == 422
    assert "insufficient funds" in resp.json()["detail"]


async def test_missing_wallet_404_names_the_id(client):
    sender = await make_wallet(client, balance="10.0000")
    ghost = str(uuid.uuid4())

    resp = await client.post(
        "/api/v1/transfers",
        headers={**AUTH, "Idempotency-Key": "ghost-1"},
        json={"from_wallet_id": sender, "to_wallet_id": ghost, "amount": "1.0000"},
    )
    assert resp.status_code == 404
    assert ghost in resp.json()["detail"]


async def test_self_transfer_rejected_before_db(client):
    wallet = await make_wallet(client, balance="10.0000")
    resp = await client.post(
        "/api/v1/transfers",
        headers={**AUTH, "Idempotency-Key": "self-1"},
        json={"from_wallet_id": wallet, "to_wallet_id": wallet, "amount": "1.0000"},
    )
    assert resp.status_code == 422


async def test_balance_overflow_is_422_not_500(client, db):
    # Сумма проходит валидацию по NUMERIC(19,4), а баланс получателя после
    # зачисления из диапазона выходит. Без обработки 22003 это была бы 500.
    wallet = await make_wallet(client)
    near_limit = "999999999999999.0000"

    first = await client.post(
        f"/api/v1/wallets/{wallet}/deposit",
        headers={**AUTH, "Idempotency-Key": "big-1"},
        json={"amount": near_limit},
    )
    assert first.status_code == 200

    second = await client.post(
        f"/api/v1/wallets/{wallet}/deposit",
        headers={**AUTH, "Idempotency-Key": "big-2"},
        json={"amount": near_limit},
    )
    assert second.status_code == 422, second.text

    # Переполнение откатило и вставку ключа, и запись в леджере.
    count = await db.scalar(select(func.count()).select_from(Transaction))
    assert count == 1


@pytest.mark.parametrize(
    "amount",
    [
        "-50.0000",  # отрицательное — списание в обход проверки баланса
        "0",  # нулевая запись в леджере — шум
        "10.00001",  # превышение масштаба: NUMERIC(19,4) молча округлит
        "99999999999999999999.0000",  # вне диапазона NUMERIC(19,4)
    ],
)
async def test_invalid_amounts_rejected(client, amount, db):
    wallet = await make_wallet(client)
    resp = await client.post(
        f"/api/v1/wallets/{wallet}/deposit",
        headers={**AUTH, "Idempotency-Key": f"bad-{amount}"},
        json={"amount": amount},
    )
    assert resp.status_code == 422

    # Отклонено до обращения к БД: ни записи в леджере, ни сожжённого ключа.
    count = await db.scalar(select(func.count()).select_from(Transaction))
    assert count == 0
