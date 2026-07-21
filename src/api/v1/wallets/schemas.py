import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from src.domain.values import Amount, MoneyOut
from src.infra.models import OperationType


class DepositRequest(BaseModel):
    amount: Amount


class TransactionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    correlation_id: uuid.UUID | None
    amount: MoneyOut
    operation_type: OperationType
    created_at: datetime


class WalletResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    cached_balance: MoneyOut
    created_at: datetime


class WalletDetailResponse(WalletResponse):
    transactions: list[TransactionResponse]
