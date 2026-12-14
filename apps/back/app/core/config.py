"""환경 설정. 값은 .env 에서 읽는다 (.env.example 참조)."""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # postgresql+asyncpg://... 형식. Supabase Shared Pooler 의 session mode(5432)를 쓴다.
    database_url: str

    supabase_project_ref: str
    # 비워두면 project_ref 로부터 만든다.
    supabase_jwks_url: str | None = None

    app_env: str = "local"
    app_timezone: str = "Asia/Seoul"
    cors_origins: str = "http://localhost:3000"

    @property
    def jwks_url(self) -> str:
        if self.supabase_jwks_url:
            return self.supabase_jwks_url
        return f"https://{self.supabase_project_ref}.supabase.co/auth/v1/.well-known/jwks.json"

    @property
    def jwt_issuer(self) -> str:
        return f"https://{self.supabase_project_ref}.supabase.co/auth/v1"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # 값은 .env / 환경변수에서 주입된다
