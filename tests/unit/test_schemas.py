import uuid
from decimal import Decimal

import pytest
from pydantic import ValidationError

from src.api.v1.transfers.schemas import TransferRequest
from src.api.v1.wallets.schemas import DepositRequest, WalletResponse


@pytest.mark.parametrize(
    "amount",
    [
        "-50.0000",  # отрицательное — списание в обход проверки баланса
        "0",  # нулевая запись в леджере — шум
        "10.00001",  # превышение масштаба: NUMERIC(19,4) молча округлит
        "99999999999999999999.0000",  # вне диапазона NUMERIC(19,4)
    ],
)
def test_invalid_amount_rejected(amount):
    with pytest.raises(ValidationError):
        DepositRequest(amount=amount)


@pytest.mark.parametrize("amount", ["0.0001", "10", "10.5", "1000000.9999"])
def test_valid_amount_accepted(amount):
    assert DepositRequest(amount=amount).amount == Decimal(amount)


def test_amount_accepts_string_and_number_identically():
    # Строка предпочтительна, но число тоже принимается и не теряет точность на
    # пути через Pydantic.
    assert DepositRequest(amount="10.25").amount == DepositRequest(amount=10.25).amount


def test_self_transfer_rejected():
    wallet_id = uuid.uuid4()
    with pytest.raises(ValidationError):
        TransferRequest(
            from_wallet_id=wallet_id, to_wallet_id=wallet_id, amount="1.0000"
        )


def test_transfer_between_different_wallets_accepted():
    payload = TransferRequest(
        from_wallet_id=uuid.uuid4(), to_wallet_id=uuid.uuid4(), amount="1.0000"
    )
    assert payload.amount == Decimal("1.0000")


def test_money_serialized_as_fixed_scale_string():
    # Единый формат для всех денежных полей: иначе перевод отдавал бы "250.25"
    # рядом с балансом "750.2500".
    dumped = WalletResponse(
        id=uuid.uuid4(),
        cached_balance=Decimal("250.25"),
        created_at="2026-01-01T00:00:00Z",
    ).model_dump(mode="json")

    assert dumped["cached_balance"] == "250.2500"
    assert isinstance(dumped["cached_balance"], str)
