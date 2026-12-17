"""Configuration loaded from environment variables / .env."""

from __future__ import annotations

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    autocount_base_url: str = Field(
        default="https://accounting-api.autocountcloud.com",
        alias="AUTOCOUNT_BASE_URL",
    )
    autocount_key_id: str = Field(..., alias="AUTOCOUNT_KEY_ID")
    autocount_api_key: str = Field(..., alias="AUTOCOUNT_API_KEY")
    autocount_account_book_id: str = Field(..., alias="AUTOCOUNT_ACCOUNT_BOOK_ID")

    mcp_api_key: str = Field(..., alias="MCP_API_KEY")
    mcp_destructive_api_key: str | None = Field(
        default=None, alias="MCP_DESTRUCTIVE_API_KEY"
    )
    mcp_host: str = Field(default="0.0.0.0", alias="MCP_HOST")
    mcp_port: int = Field(default=8000, alias="MCP_PORT")

    @model_validator(mode="after")
    def _normalize_base_url(self) -> "Settings":
        base = self.autocount_base_url.rstrip("/")
        book = self.autocount_account_book_id.strip()
        if book and base.endswith(f"/{book}"):
            base = base[: -(len(book) + 1)]
        self.autocount_base_url = base
        self.autocount_account_book_id = book
        return self
