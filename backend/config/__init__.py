import os
import re
from decimal import Decimal
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore", hide_input_in_errors=True)
    app_name: str = Field(default="AI Receptionist", min_length=1)
    app_env: Literal["development", "test", "production"] = "development"
    voice_data_mode: Literal["synthetic", "snapshot"] = "synthetic"
    gpt_input_per_million: Decimal | None = Field(
        default=None, ge=0, le=10000, allow_inf_nan=False
    )
    gpt_output_per_million: Decimal | None = Field(
        default=None, ge=0, le=10000, allow_inf_nan=False
    )
    stt_per_minute: Decimal | None = Field(
        default=None, ge=0, le=10000, allow_inf_nan=False
    )
    tts_per_thousand: Decimal | None = Field(
        default=None, ge=0, le=10000, allow_inf_nan=False
    )
    media_per_minute: Decimal | None = Field(
        default=None, ge=0, le=10000, allow_inf_nan=False
    )
    app_host: str = "127.0.0.1"
    app_port: int = Field(default=8080, ge=1, le=65535)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    database_url: SecretStr = SecretStr("")
    company_database_url: SecretStr = SecretStr("")
    company_database_read_only: Literal[True] = True
    company_data_source_enabled: Literal[False] = False

    @field_validator(
        "company_database_read_only", "company_data_source_enabled", mode="before"
    )
    @classmethod
    def boolean(cls, value):
        return {"true": True, "false": False}.get(str(value).lower(), value)

    @field_validator("database_url")
    @classmethod
    def local_only(cls, value):
        url = value.get_secret_value()
        if url and not re.fullmatch(
            r"postgresql\+psycopg://receptionist:[A-Za-z0-9_-]+@127\.0\.0\.1:5433/receptionist",
            url,
        ):
            raise ValueError("Expected the dedicated local Phase 0 database")
        return value


def settings():
    return Settings(
        _env_file=".env"
        if os.getenv("APP_ENV", "development") == "development"
        else None
    )
