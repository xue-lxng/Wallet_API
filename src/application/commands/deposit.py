import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domain.exceptions import WalletNotFoundError
from src.infra.models import OperationType, Transaction, Wallet


async def deposit(
    session: AsyncSession, wallet_id: uuid.UUID, amount: Decimal
) -> Wallet:
    stmt = (
        select(Wallet)
        .where(Wallet.id == wallet_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    wallet = (await session.execute(stmt)).scalar_one_or_none()
    if wallet is None:
        raise WalletNotFoundError(wallet_id)

    session.add(
        Transaction(
            wallet_id=wallet.id,
            amount=amount,
            operation_type=OperationType.DEPOSIT,
            correlation_id=None,
        )
    )
    wallet.cached_balance += amount

    await session.flush()
    return wallet
