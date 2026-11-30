import json
from typing import Annotated
from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field, field_validator, model_validator
from sqlalchemy.engine import make_url
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = PROJECT_ROOT / "backend"
WORKSPACE_ROOT = PROJECT_ROOT.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(
            WORKSPACE_ROOT / ".env.local",
            WORKSPACE_ROOT / ".env",
            PROJECT_ROOT / ".env",
            PROJECT_ROOT / ".env.local",
            BACKEND_ROOT / ".env",
        ),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    database_url: str = f"sqlite:///{BACKEND_ROOT / 'invento.db'}"
    database_url_unpooled: str | None = None
    gemini_api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("GEMINI_API_KEY", "GOOGLE_API_KEY"),
    )
    gemini_llm_model: str = "gemini-2.5-flash"
    gemini_tts_model: str = "gemini-2.5-flash-preview-tts"
    gemini_tts_voice: str = "Kore"
    cors_origins: Annotated[list[str], NoDecode] = Field(default_factory=lambda: ["http://localhost:3427"])

    @model_validator(mode="after")
    def direct_connection(self):
        if not self.database_url.startswith(("postgres://", "postgresql://", "postgresql+psycopg://")):
            self.database_url_unpooled = None
            return self
        url = make_url(self.database_url_unpooled or self.database_url)
        # Neon's direct endpoint differs only by the endpoint's -pooler suffix.
        host = url.host or ""
        if host.endswith(".neon.tech"):
            endpoint, suffix = host.split(".", 1)
            url = url.set(host=endpoint.removesuffix("-pooler") + "." + suffix)
        self.database_url_unpooled = url.render_as_string(hide_password=False)
        return self

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_origins(cls, value: object) -> object:
        if isinstance(value, str):
            if value.lstrip().startswith("["):
                return json.loads(value)
            return [item.strip() for item in value.split(",") if item.strip()]
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
