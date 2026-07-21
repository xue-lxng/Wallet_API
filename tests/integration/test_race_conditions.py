import asyncio
from decimal import Decimal

from sqlalchemy import func, select

from src.infra.models import Transaction, Wallet
from tests.integration.conftest import AUTH, make_wallet

# Больше двух конкурентов. При двух запросы стабильно сериализуются по удаче
# планировщика на быстрой локальной БД, и тест проходит даже с удалённым
# FOR UPDATE, то есть ничего не доказывает. Проверено: на 2 — 5/5 зелёных без
# блокировки, на 25 — 5/5 красных.
CONTENDERS = 25


async def test_concurrent_transfers_cannot_overdraw(client, db):
    sender = await make_wallet(client, balance="100.0000")
    receiver = await make_wallet(client)

    async def send(key: str):
        return await client.post(
            "/api/v1/transfers",
            headers={**AUTH, "Idempotency-Key": key},
            json={
                "from_wallet_id": sender,
                "to_wallet_id": receiver,
                "amount": "100.0000",
            },
        )

    results = await asyncio.gather(*[send(f"race-{i}") for i in range(CONTENDERS)])
    statuses = sorted(r.status_code for r in results)

    # 1. Ровно один успех и остальные отклонены штатно. Проверка «баланс не ушёл
    #    в минус» прошла бы и в случае, когда все переводы выполнились, а лишние
    #    отсёк CHECK-constraint с 500 — то есть на сломанном сервисе.
    assert statuses == [200] + [422] * (CONTENDERS - 1), [r.text for r in results]

    winner = next(r for r in results if r.status_code == 200)

    # 2. Баланс отправителя ровно ноль, а не просто неотрицательный.
    sender_row = await db.get(Wallet, sender)
    await db.refresh(sender_row)
    assert sender_row.cached_balance == Decimal("0.0000")

    # 3. Получатель получил ровно один перевод.
    receiver_row = await db.get(Wallet, receiver)
    await db.refresh(receiver_row)
    assert receiver_row.cached_balance == Decimal("100.0000")

    # 4. Победивший перевод оставил ровно две записи, проигравшие — ни одной.
    correlation_id = winner.json()["correlation_id"]
    legs = await db.scalar(
        select(func.count())
        .select_from(Transaction)
        .where(Transaction.correlation_id == correlation_id)
    )
    assert legs == 2

    total_transfer_rows = await db.scalar(
        select(func.count())
        .select_from(Transaction)
        .where(Transaction.correlation_id.is_not(None))
    )
    assert total_transfer_rows == 2


async def test_opposite_direction_transfers_do_not_deadlock(client, db):
    # Тест, доказывающий детерминированный порядок блокировок: при блокировке
    # только отправителя эти две транзакции взяли бы блокировки в обратном
    # порядке, Postgres убил бы одну с 40P01, и это вышло бы наружу как 500.
    a = await make_wallet(client, balance="500.0000")
    b = await make_wallet(client, balance="500.0000")

    async def send(key: str, src: str, dst: str):
        return await client.post(
            "/api/v1/transfers",
            headers={**AUTH, "Idempotency-Key": key},
            json={"from_wallet_id": src, "to_wallet_id": dst, "amount": "100.0000"},
        )

    first, second = await asyncio.gather(send("cross-a", a, b), send("cross-b", b, a))

    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text

    wallet_a = await db.get(Wallet, a)
    wallet_b = await db.get(Wallet, b)
    await db.refresh(wallet_a)
    await db.refresh(wallet_b)

    # Встречные равные переводы возвращают исходные балансы.
    assert wallet_a.cached_balance == Decimal("500.0000")
    assert wallet_b.cached_balance == Decimal("500.0000")


async def test_concurrent_deposits_do_not_lose_updates(client, db):
    wallet = await make_wallet(client)

    async def send(key: str):
        return await client.post(
            f"/api/v1/wallets/{wallet}/deposit",
            headers={**AUTH, "Idempotency-Key": key},
            json={"amount": "50.0000"},
        )

    results = await asyncio.gather(*[send(f"dep-{i}") for i in range(5)])
    assert all(r.status_code == 200 for r in results)

    row = await db.get(Wallet, wallet)
    await db.refresh(row)
    assert row.cached_balance == Decimal("250.0000")

    ledger_total = await db.scalar(
        select(func.coalesce(func.sum(Transaction.amount), 0)).where(
            Transaction.wallet_id == wallet
        )
    )
    # Снапшот и леджер обязаны сходиться — ради этого инварианта всё и сделано.
    assert ledger_total == row.cached_balance
