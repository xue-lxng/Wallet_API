import uuid
from decimal import Decimal

from src.domain.exceptions import (
    DomainError,
    IdempotencyConflictError,
    InsufficientFundsError,
    WalletNotFoundError,
)


def test_wallet_not_found_is_404_and_names_the_id():
    wallet_id = uuid.uuid4()
    exc = WalletNotFoundError(wallet_id)
    assert exc.status_code == 404
    # id обязан быть в тексте: невнятная 404 на операции с двумя кошельками
    # мучительна при отладке.
    assert str(wallet_id) in exc.detail


def test_insufficient_funds_is_422_and_keeps_numbers_out_of_the_response():
    wallet_id = uuid.uuid4()
    exc = InsufficientFundsError(wallet_id, Decimal("10.0000"), Decimal("99.0000"))
    assert exc.status_code == 422
    assert str(wallet_id) in exc.detail

    # Баланс наружу не отдаём: иначе 422 превращается в оракул чужого баланса.
    # Сам id клиент только что прислал сам, так что он ничего не раскрывает.
    assert "10.0000" not in exc.detail

    # Но для логов и отладки числа обязаны остаться на самом исключении.
    assert exc.balance == Decimal("10.0000")
    assert exc.requested == Decimal("99.0000")


def test_idempotency_conflict_is_409():
    exc = IdempotencyConflictError("key-1")
    assert exc.status_code == 409
    assert "key-1" in exc.detail


def test_all_domain_errors_are_catchable_as_base():
    # На базовом классе висит единственный обработчик в main.py, поэтому любая
    # новая доменная ошибка обязана от него наследоваться.
    for exc in (
        WalletNotFoundError(uuid.uuid4()),
        InsufficientFundsError(uuid.uuid4(), Decimal("0"), Decimal("1")),
        IdempotencyConflictError("k"),
    ):
        assert isinstance(exc, DomainError)
