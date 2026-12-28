import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import PostgresDsn, computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict

APP_DIR = Path(__file__).parent.parent / "app"


class Settings(BaseSettings):
    APP_DEBUG: bool = False
    APP_ENV: Literal["DEV", "PROD"] = "DEV"
    APP_URL: str = "http://localhost"
    APP_DOMAIN: str = "localhost"
    APP_ADMIN_MAIL: str = "admin@example.com"
    APP_API_DOCS: str | None = os.getenv("APP_API_DOCS")

    PROJECT_DIR: os.PathLike[str] = Path(__file__).parent.parent

    DB_USERNAME: str | None = os.getenv("DB_USERNAME")
    DB_PASSWORD: str | None = os.getenv("DB_PASSWORD")
    DB_HOST: str | None = os.getenv("DB_HOST")
    DB_PORT: int | None = int(os.getenv("DB_PORT", "5432"))
    DB_DATABASE: str | None = os.getenv("DB_DATABASE")

    @computed_field(return_type=PostgresDsn | None)
    @property
    def DB_POSTGRES_URL(self) -> PostgresDsn | None:
        if self.DB_HOST and self.DB_DATABASE:
            return PostgresDsn.build(
                scheme="postgresql+psycopg",
                username=self.DB_USERNAME,
                password=self.DB_PASSWORD,
                host=self.DB_HOST,
                port=self.DB_PORT,
                path=self.DB_DATABASE,
            )
        return None

    API_KEY_RESEND: str | None = os.getenv("API_KEY_RESEND")
    # Signs the management links sent by e-mail; without it no link is sent or accepted.
    APP_SECRET_KEY: str | None = os.getenv("APP_SECRET_KEY")
    # Opens the admin routes (X-Admin-Key); without it they are closed to everybody.
    APP_ADMIN_KEY: str | None = os.getenv("APP_ADMIN_KEY")

    SENTRY_DSN: str | None = os.getenv("SENTRY_DSN")
    SLACK_WEBHOOK_URL: str | None = os.getenv("SLACK_WEBHOOK_URL")

    model_config = SettingsConfigDict(
        env_prefix="", env_file_encoding="utf-8", env_file=f"{APP_DIR}/.env", extra="allow"
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
