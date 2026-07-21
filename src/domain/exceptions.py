import uuid
from decimal import Decimal


class DomainError(Exception):
    status_code: int = 400

    def __init__(self, detail: str) -> None:
        self.detail = detail
        super().__init__(detail)


class WalletNotFoundError(DomainError):
    status_code = 404

    def __init__(self, wallet_id: uuid.UUID) -> None:
        super().__init__(f"Wallet {wallet_id} not found")
        self.wallet_id = wallet_id


class InsufficientFundsError(DomainError):
    status_code = 422

    def __init__(
        self, wallet_id: uuid.UUID, balance: Decimal, requested: Decimal
    ) -> None:
        # Баланс в текст ошибки не попадает. Сейчас ключ один на всех, но как
        # только кошельки станут принадлежать пользователям, эта 422 станет
        # оракулом: перебором id и заведомо большой суммой чужой баланс
        # вычитывается из ответа. Числа остаются полями исключения - для логов.
        super().__init__(f"Wallet {wallet_id} has insufficient funds")
        self.wallet_id = wallet_id
        self.balance = balance
        self.requested = requested


class IdempotencyConflictError(DomainError):
    status_code = 409

    def __init__(self, key: str) -> None:
        super().__init__(
            f"Idempotency-Key '{key}' was already used with a different request payload"
        )
        self.key = key
