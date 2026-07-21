import uuid
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domain.exceptions import InsufficientFundsError, WalletNotFoundError
from src.infra.models import OperationType, Transaction, Wallet


@dataclass(frozen=True)
class TransferResult:
    correlation_id: uuid.UUID
    from_wallet_id: uuid.UUID
    to_wallet_id: uuid.UUID
    amount: Decimal
    from_balance: Decimal
    to_balance: Decimal


async def transfer(
    session: AsyncSession,
    from_wallet_id: uuid.UUID,
    to_wallet_id: uuid.UUID,
    amount: Decimal,
) -> TransferResult:
    if from_wallet_id == to_wallet_id:
        raise ValueError("from_wallet_id and to_wallet_id must differ")
    stmt = (
        select(Wallet)
        .where(Wallet.id.in_([from_wallet_id, to_wallet_id]))
        .order_by(Wallet.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    wallets = {w.id: w for w in (await session.execute(stmt)).scalars()}

    for wallet_id in (from_wallet_id, to_wallet_id):
        if wallet_id not in wallets:
            raise WalletNotFoundError(wallet_id)

    sender = wallets[from_wallet_id]
    receiver = wallets[to_wallet_id]

    if sender.cached_balance < amount:
        raise InsufficientFundsError(sender.id, sender.cached_balance, amount)

    correlation_id = uuid.uuid4()
    session.add_all(
        [
            Transaction(
                wallet_id=sender.id,
                correlation_id=correlation_id,
                amount=-amount,
                operation_type=OperationType.TRANSFER_OUT,
            ),
            Transaction(
                wallet_id=receiver.id,
                correlation_id=correlation_id,
                amount=amount,
                operation_type=OperationType.TRANSFER_IN,
            ),
        ]
    )

    sender.cached_balance -= amount
    receiver.cached_balance += amount

    await session.flush()

    return TransferResult(
        correlation_id=correlation_id,
        from_wallet_id=sender.id,
        to_wallet_id=receiver.id,
        amount=amount,
        from_balance=sender.cached_balance,
        to_balance=receiver.cached_balance,
    )
