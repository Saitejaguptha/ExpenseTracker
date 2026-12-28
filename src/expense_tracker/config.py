"""Settings, read from environment variables or the .env file in the project folder."""

from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from pydantic import Field, SecretStr, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from expense_tracker.utils.errors import ConfigError

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    """Application configuration loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        hide_input_in_errors=True,
    )

    supabase_url: str
    supabase_secret_key: SecretStr
    timezone: str = "Asia/Kolkata"
    request_timeout_seconds: float = Field(default=15, gt=0, le=120)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    mcp_auth_token: SecretStr | None = Field(default=None, min_length=32)
    mcp_http_port: int = Field(default=8000, ge=1, le=65535)

    @field_validator("supabase_url")
    @classmethod
    def _check_url(cls, value: str) -> str:
        """Validate and normalize the Supabase project URL."""
        url = urlsplit(value.strip())
        local = url.hostname in ("127.0.0.1", "localhost")
        if not url.hostname or not (url.scheme == "https" or (url.scheme == "http" and local)):
            raise ValueError("must look like https://<project-ref>.supabase.co")
        return value.strip().rstrip("/")

    @field_validator("supabase_secret_key")
    @classmethod
    def _check_key(cls, value: SecretStr) -> SecretStr:
        """Ensure the Supabase key is a secret key."""
        if not value.get_secret_value().startswith("sb_secret_"):
            raise ValueError("must be the secret key that starts with sb_secret_, not a legacy or publishable key")
        return value

    @field_validator("timezone")
    @classmethod
    def _check_timezone(cls, value: str) -> str:
        """Ensure the timezone is a valid IANA zone name."""
        try:
            ZoneInfo(value)
        except (KeyError, OSError, ValueError) as exc:
            raise ValueError("must be a timezone name such as Asia/Kolkata") from exc
        return value


def load_settings() -> Settings:
    """Read the settings, or raise ConfigError naming every variable to fix."""
    try:
        return Settings()  # type: ignore[call-arg]  # values come from the environment
    except ValidationError as exc:
        problems = [
            f"  {'.'.join(str(part) for part in error['loc']).upper()}: {error['msg'].removeprefix('Value error, ')}"
            for error in exc.errors()
        ]
        raise ConfigError("Check the settings in .env (see .env.example):\n" + "\n".join(problems)) from None
