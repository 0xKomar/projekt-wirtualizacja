from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings
from sqlalchemy import URL


class Settings(BaseSettings):
    postgres_db: str = Field(min_length=1)
    postgres_user: str = Field(min_length=1)
    postgres_password: SecretStr = Field(min_length=1)
    db_host: str = Field(min_length=1)
    db_port: int = Field(ge=1, le=65535)

    @property
    def database_url(self) -> URL:
        return URL.create(
            drivername="postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.db_host,
            port=self.db_port,
            database=self.postgres_db,
        )


class ApiSettings(BaseSettings):
    device_offline_after_seconds: int = Field(default=60, gt=0)
    event_scan_interval_seconds: int = Field(default=5, gt=0, le=300)
    # Empty: no cache (tests). Compose sets redis://redis:6379/0.
    redis_url: str = ""
