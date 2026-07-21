from fastapi import APIRouter, Request, status

from src.api.dependencies import IdempotencyKeyDep, SessionDep
from src.api.idempotency import idempotent
from src.api.v1.transfers.schemas import TransferRequest, TransferResponse
from src.application.commands.transfer import transfer

router = APIRouter(prefix="/transfers", tags=["transfers"])


@router.post(
    "",
    response_model=TransferResponse,
    summary="Перевести средства между кошельками",
)
@idempotent(status_code=status.HTTP_200_OK)
async def transfer_endpoint(
    request: Request,
    payload: TransferRequest,
    session: SessionDep,
    idempotency_key: IdempotencyKeyDep,
) -> TransferResponse:
    result = await transfer(
        session, payload.from_wallet_id, payload.to_wallet_id, payload.amount
    )
    return TransferResponse(**vars(result))
