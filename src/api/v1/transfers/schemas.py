import uuid
from typing import Self

from pydantic import BaseModel, model_validator

from src.domain.values import Amount, MoneyOut


class TransferRequest(BaseModel):
    from_wallet_id: uuid.UUID
    to_wallet_id: uuid.UUID
    amount: Amount

    @model_validator(mode="after")
    def reject_self_transfer(self) -> Self:
        if self.from_wallet_id == self.to_wallet_id:
            raise ValueError("from_wallet_id and to_wallet_id must differ")
        return self


class TransferResponse(BaseModel):
    correlation_id: uuid.UUID
    from_wallet_id: uuid.UUID
    to_wallet_id: uuid.UUID
    amount: MoneyOut
    from_balance: MoneyOut
    to_balance: MoneyOut
