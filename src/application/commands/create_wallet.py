from sqlalchemy.ext.asyncio import AsyncSession

from src.infra.models import Wallet


async def create_wallet(session: AsyncSession) -> Wallet:
    wallet = Wallet()
    session.add(wallet)
    await session.flush()
    return wallet
