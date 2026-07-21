import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domain.exceptions import WalletNotFoundError
from src.infra.models import Transaction, Wallet

HISTORY_LIMIT = 100


async def get_balance(
    session: AsyncSession, wallet_id: uuid.UUID
) -> tuple[Wallet, list[Transaction]]:
    await session.connection(
        execution_options={"isolation_level": "REPEATABLE READ"}
    )

    wallet = await session.get(Wallet, wallet_id)
    if wallet is None:
        raise WalletNotFoundError(wallet_id)

    stmt = (
        select(Transaction)
        .where(Transaction.wallet_id == wallet_id)
        .order_by(Transaction.created_at.desc(), Transaction.id.desc())
        .limit(HISTORY_LIMIT)
    )
    transactions = list((await session.execute(stmt)).scalars())

    return wallet, transactions
