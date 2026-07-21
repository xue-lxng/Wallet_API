import pytest
from pydantic import ValidationError

from src.infra.config import Settings

REQUIRED = ("DATABASE_URL", "API_KEY")


@pytest.fixture
def clean_env(monkeypatch):
    for name in (*REQUIRED, "TEST_DATABASE_URL"):
        monkeypatch.delenv(name, raising=False)


@pytest.mark.parametrize("missing", REQUIRED)
def test_missing_required_setting_fails_fast(clean_env, monkeypatch, missing):
    # Задаём всё, кроме одной переменной, и ждём падения именно из-за неё.
    # Дефолт вместо ошибки означал бы, что прод может молча подняться с ключом
    # разработчика или с базой на localhost.
    for name in REQUIRED:
        if name != missing:
            monkeypatch.setenv(name, "x")

    with pytest.raises(ValidationError) as err:
        Settings(_env_file=None)

    assert missing.lower() in str(err.value).lower()


def test_test_database_url_is_optional(clean_env, monkeypatch):
    # Приложению он не нужен, поэтому его отсутствие не должно валить старт.
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@localhost/db")
    monkeypatch.setenv("API_KEY", "k")

    assert Settings(_env_file=None).test_database_url is None
