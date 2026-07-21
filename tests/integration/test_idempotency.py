import asyncio

from sqlalchemy import func, select

from src.infra.models import IdempotencyKey, Transaction
from tests.integration.conftest import AUTH, make_wallet


async def test_replayed_deposit_does_not_double_credit(client, db):
    wallet = await make_wallet(client)
    headers = {**AUTH, "Idempotency-Key": "dep-once"}
    body = {"amount": "75.0000"}

    first = await client.post(
        f"/api/v1/wallets/{wallet}/deposit", headers=headers, json=body
    )
    second = await client.post(
        f"/api/v1/wallets/{wallet}/deposit", headers=headers, json=body
    )

    assert first.status_code == 200
    assert second.json() == first.json()
    assert second.json()["cached_balance"] == "75.0000"

    rows = await db.scalar(select(func.count()).select_from(Transaction))
    assert rows == 1


async def test_concurrent_duplicates_execute_once(client, db):
    # Дубликат блокируется на первичном ключе до коммита оригинала, поэтому к
    # моменту IntegrityError сохранённый ответ гарантированно полный: состояния
    # «строка есть, тело пустое» не существует.
    wallet = await make_wallet(client)
    headers = {**AUTH, "Idempotency-Key": "dep-concurrent"}
    body = {"amount": "30.0000"}

    results = await asyncio.gather(
        *[
            client.post(f"/api/v1/wallets/{wallet}/deposit", headers=headers, json=body)
            for _ in range(4)
        ]
    )

    assert all(r.status_code == 200 for r in results)
    assert all(r.json() == results[0].json() for r in results)

    rows = await db.scalar(select(func.count()).select_from(Transaction))
    assert rows == 1


async def test_same_key_different_payload_is_409(client):
    wallet = await make_wallet(client)
    headers = {**AUTH, "Idempotency-Key": "mutated"}

    first = await client.post(
        f"/api/v1/wallets/{wallet}/deposit",
        headers=headers,
        json={"amount": "100.0000"},
    )
    assert first.status_code == 200

    second = await client.post(
        f"/api/v1/wallets/{wallet}/deposit",
        headers=headers,
        json={"amount": "1000.0000"},
    )
    # Повтор старого ответа сообщил бы клиенту, что прошло пополнение на 1000.
    assert second.status_code == 409
    assert "different request payload" in second.json()["detail"]


async def test_equivalent_amount_spelling_replays_instead_of_409(client, db):
    # Клиент, повторяющий запрос после таймаута, вправе записать ту же сумму
    # иначе. Это тот же перевод, а не «изменённые данные»: он обязан получить
    # сохранённый ответ, иначе деньги зависают между 409 и неизвестностью.
    wallet = await make_wallet(client)
    headers = {**AUTH, "Idempotency-Key": "same-money"}

    first = await client.post(
        f"/api/v1/wallets/{wallet}/deposit", headers=headers, json={"amount": "100.0"}
    )
    second = await client.post(
        f"/api/v1/wallets/{wallet}/deposit", headers=headers, json={"amount": "100.0000"}
    )

    assert first.status_code == 200
    assert second.status_code == 200
    assert second.json() == first.json()

    rows = await db.scalar(select(func.count()).select_from(Transaction))
    assert rows == 1


async def test_key_reused_across_endpoints_is_409(client):
    # Без request_hash это вернуло бы тело ответа пополнения на запрос перевода
    # со статусом 200.
    sender = await make_wallet(client, balance="100.0000")
    receiver = await make_wallet(client)
    headers = {**AUTH, "Idempotency-Key": "shared-key"}

    first = await client.post(
        f"/api/v1/wallets/{sender}/deposit", headers=headers, json={"amount": "5.0000"}
    )
    assert first.status_code == 200

    second = await client.post(
        "/api/v1/transfers",
        headers=headers,
        json={"from_wallet_id": sender, "to_wallet_id": receiver, "amount": "5.0000"},
    )
    assert second.status_code == 409


async def test_failed_request_does_not_burn_the_key(client, db):
    # Ошибка откатывает вставку ключа вместе со всем остальным, поэтому клиент
    # может безопасно повторить запрос с тем же ключом.
    sender = await make_wallet(client, balance="10.0000")
    receiver = await make_wallet(client)
    headers = {**AUTH, "Idempotency-Key": "retry-me"}
    body = {"from_wallet_id": sender, "to_wallet_id": receiver, "amount": "500.0000"}

    failed = await client.post("/api/v1/transfers", headers=headers, json=body)
    assert failed.status_code == 422

    stored = await db.scalar(
        select(func.count())
        .select_from(IdempotencyKey)
        .where(IdempotencyKey.key == "retry-me")
    )
    assert stored == 0

    await client.post(
        f"/api/v1/wallets/{sender}/deposit",
        headers={**AUTH, "Idempotency-Key": "top-up"},
        json={"amount": "1000.0000"},
    )
    retried = await client.post("/api/v1/transfers", headers=headers, json=body)
    assert retried.status_code == 200


async def test_missing_idempotency_key_is_422(client):
    wallet = await make_wallet(client)
    resp = await client.post(
        f"/api/v1/wallets/{wallet}/deposit", headers=AUTH, json={"amount": "1.0000"}
    )
    assert resp.status_code == 422
