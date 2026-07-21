import uuid
from types import SimpleNamespace

from src.api.idempotency import _request_fingerprint
from src.api.v1.transfers.schemas import TransferRequest
from src.api.v1.wallets.schemas import DepositRequest


def fake_request(method: str = "POST", path: str = "/api/v1/wallets/x/deposit"):
    # _request_fingerprint читает только method и url.path, поэтому полноценный
    # Request здесь не нужен.
    return SimpleNamespace(method=method, url=SimpleNamespace(path=path))


def test_same_request_gives_same_hash():
    kwargs = {"payload": DepositRequest(amount="10.0000")}
    assert _request_fingerprint(fake_request(), kwargs) == _request_fingerprint(
        fake_request(), kwargs
    )


def test_different_amount_changes_hash():
    a = _request_fingerprint(fake_request(), {"payload": DepositRequest(amount="10")})
    b = _request_fingerprint(fake_request(), {"payload": DepositRequest(amount="1000")})
    assert a != b


def test_different_path_changes_hash():
    kwargs = {"payload": DepositRequest(amount="10")}
    a = _request_fingerprint(fake_request(path="/api/v1/wallets/aaa/deposit"), kwargs)
    b = _request_fingerprint(fake_request(path="/api/v1/wallets/bbb/deposit"), kwargs)
    assert a != b


def test_different_endpoint_changes_hash():
    # Тот же ключ на другом эндпоинте обязан давать другой хеш, иначе повтор
    # вернул бы тело ответа пополнения на запрос перевода.
    deposit = _request_fingerprint(
        fake_request(path="/api/v1/wallets/x/deposit"),
        {"payload": DepositRequest(amount="5")},
    )
    transfer = _request_fingerprint(
        fake_request(path="/api/v1/transfers"),
        {
            "payload": TransferRequest(
                from_wallet_id=uuid.uuid4(), to_wallet_id=uuid.uuid4(), amount="5"
            )
        },
    )
    assert deposit != transfer


def test_non_model_arguments_ignored():
    # В kwargs приходят session, request и path-параметры; в отпечаток должно
    # попадать только тело запроса, иначе хеш не воспроизвёлся бы между
    # запросами.
    base = {"payload": DepositRequest(amount="10")}
    noisy = {**base, "session": object(), "idempotency_key": "k-1"}
    assert _request_fingerprint(fake_request(), base) == _request_fingerprint(
        fake_request(), noisy
    )


def test_equivalent_amount_spellings_give_same_hash():
    # "100", "100.0" и "100.0000" - одна сумма. Клиент, повторяющий запрос
    # после таймаута, вправе записать её иначе, и получить он должен
    # сохранённый ответ, а не 409 на ровном месте.
    hashes = {
        _request_fingerprint(fake_request(), {"payload": DepositRequest(amount=raw)})
        for raw in ("100", "100.0", "100.00", "100.0000")
    }
    assert len(hashes) == 1


def test_amount_normalization_does_not_merge_different_sums():
    # Нормализация не должна зайти так далеко, чтобы склеить разные суммы.
    a = _request_fingerprint(fake_request(), {"payload": DepositRequest(amount="10")})
    b = _request_fingerprint(fake_request(), {"payload": DepositRequest(amount="10.1")})
    assert a != b


def test_hash_is_sha256_hex():
    digest = _request_fingerprint(
        fake_request(), {"payload": DepositRequest(amount="1")}
    )
    assert len(digest) == 64
    int(digest, 16)
