import pytest
from sqlalchemy.exc import IntegrityError

from src.api.idempotency import PG_UNIQUE_VIOLATION


class FakeOrig(Exception):
    def __init__(self, sqlstate: str | None) -> None:
        self.sqlstate = sqlstate


def make_error(sqlstate: str | None) -> IntegrityError:
    return IntegrityError("stmt", {}, FakeOrig(sqlstate))


def is_duplicate(exc: IntegrityError) -> bool:
    # Ровно то условие, что стоит в декораторе.
    return getattr(exc.orig, "sqlstate", None) == PG_UNIQUE_VIOLATION


def test_unique_violation_recognised_as_duplicate():
    assert is_duplicate(make_error(PG_UNIQUE_VIOLATION))


@pytest.mark.parametrize(
    "sqlstate",
    [
        "23514",  # check_violation — нарушение CHECK баланса
        "23503",  # foreign_key_violation
        "23502",  # not_null_violation
        None,  # ошибка без SQLSTATE
    ],
)
def test_other_integrity_errors_are_not_duplicates(sqlstate):
    # Широкий except выдал бы их за успешный повтор идемпотентного запроса и
    # вернул клиенту чужой сохранённый ответ вместо ошибки.
    assert not is_duplicate(make_error(sqlstate))
