from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    # SecretStr, а не str: repr настроек попадает в трейсбеки и отладочные
    # дампы, и ключ оттуда утекает в логи открытым текстом.
    api_key: SecretStr

    test_database_url: str | None = None

    echo_sql: bool = False

    pool_size: int = 10
    max_overflow: int = 5
    pool_timeout: int = 5
    pool_recycle: int = 1800

    lock_timeout_ms: int = 3000
    statement_timeout_ms: int = 10000
    idle_in_transaction_timeout_ms: int = 15000


settings = Settings()
