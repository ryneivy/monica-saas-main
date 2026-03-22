"""MonicaConfig — configuration for the Monica system."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, Field


class NarrativeConfig(BaseModel):
    enabled: bool = True
    image_model: str = ""
    fragments_path: str = "~/.monica/fragments"


class WebConfig(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8765
    cors_origins: list[str] = Field(default_factory=list)
    cookie_domain: str = ""


class MonicaConfig(BaseModel):
    persona_path: str = ""
    db_path: str = ""
    data_dir: str = ""
    jwt_secret: str = ""
    admin_password: str = ""
    admin_path: str = ""
    default_daily_quota: int = 100
    model: str = "anthropic/claude-sonnet-4-20250514"
    api_key: str = ""
    api_base: str = ""
    settlement_model: str = ""
    temperature: float = 0.75
    max_tokens: int = 1024
    memory_window: int = 20
    max_concurrent_llm: int = 500
    narrative: NarrativeConfig = Field(default_factory=NarrativeConfig)
    web: WebConfig = Field(default_factory=WebConfig)

    def resolve_db_path(self) -> Path:
        if self.db_path:
            return Path(self.db_path)
        return Path.home() / ".monica" / "monica.db"

    def resolve_data_dir(self) -> Path:
        """Return data directory. Migrates from db_path if set."""
        if self.data_dir:
            p = Path(self.data_dir).expanduser()
        elif self.db_path:
            p = Path(self.db_path).expanduser().parent
        else:
            p = Path.home() / ".monica"
        p.mkdir(parents=True, exist_ok=True)
        return p

    def resolve_master_db_path(self) -> Path:
        return self.resolve_data_dir() / "master.db"

    def resolve_user_db_path(self, user_id: str) -> Path:
        users_dir = self.resolve_data_dir() / "users"
        users_dir.mkdir(parents=True, exist_ok=True)
        return users_dir / f"{user_id}.db"

    def resolve_jwt_secret(self) -> str:
        """Return jwt_secret, generating if empty."""
        if self.jwt_secret:
            return self.jwt_secret
        import secrets
        self.jwt_secret = secrets.token_urlsafe(32)
        return self.jwt_secret

    def resolve_admin_path(self) -> str:
        """Return admin URL path segment. Auto-generates from jwt_secret if empty."""
        if self.admin_path:
            return self.admin_path.strip("/")
        import hashlib
        h = hashlib.sha256(self.resolve_jwt_secret().encode()).hexdigest()[:10]
        return f"monica-panel-{h}"

    def resolve_persona_path(self) -> Path:
        if self.persona_path:
            return Path(self.persona_path)
        return Path(__file__).parent / "persona" / "monica.yaml"

    def resolve_settlement_model(self) -> str:
        return self.settlement_model or self.model

    @classmethod
    def load(cls, path: str | Path | None = None) -> MonicaConfig:
        """Load config from JSON file, falling back to defaults."""
        if path is None:
            path = Path("config.json")
        path = Path(path)
        if path.exists():
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            return cls(**data)
        return cls()
