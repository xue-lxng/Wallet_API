import uuid

from fastapi import APIRouter, Request, status

from src.api.dependencies import IdempotencyKeyDep, SessionDep
from src.api.idempotency import idempotent
from src.api.v1.wallets.schemas import (
    DepositRequest,
    TransactionResponse,
    WalletDetailResponse,
    WalletResponse,
)
from src.application.commands.create_wallet import create_wallet
from src.application.commands.deposit import deposit
from src.application.queries.get_balance import get_balance

router = APIRouter(prefix="/wallets", tags=["wallets"])


@router.post(
    "",
    response_model=WalletResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Создать пустой кошелёк",
)
@idempotent(status_code=status.HTTP_201_CREATED)
async def create_wallet_endpoint(
    request: Request,
    session: SessionDep,
    idempotency_key: IdempotencyKeyDep,
) -> WalletResponse:
    wallet = await create_wallet(session)
    return WalletResponse.model_validate(wallet)


@router.post(
    "/{wallet_id}/deposit",
    response_model=WalletResponse,
    summary="Пополнить кошелёк",
)
@idempotent(status_code=status.HTTP_200_OK)
async def deposit_endpoint(
    request: Request,
    wallet_id: uuid.UUID,
    payload: DepositRequest,
    session: SessionDep,
    idempotency_key: IdempotencyKeyDep,
) -> WalletResponse:
    wallet = await deposit(session, wallet_id, payload.amount)
    return WalletResponse.model_validate(wallet)


@router.get(
    "/{wallet_id}",
    response_model=WalletDetailResponse,
    summary="Баланс и последние операции",
)
async def get_wallet_endpoint(
    wallet_id: uuid.UUID, session: SessionDep
) -> WalletDetailResponse:
    wallet, transactions = await get_balance(session, wallet_id)
    return WalletDetailResponse(
        id=wallet.id,
        cached_balance=wallet.cached_balance,
        created_at=wallet.created_at,
        transactions=[TransactionResponse.model_validate(t) for t in transactions],
    )
