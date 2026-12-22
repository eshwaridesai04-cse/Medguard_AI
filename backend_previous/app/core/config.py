import base64
import hashlib
import os
from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Application configuration loaded from environment or .env file."""

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "MUDGUARD AI"
    APP_VERSION: str = "1.0.0"
    ENVIRONMENT: str = "development"

    # Primary PostgreSQL configuration (override via DATABASE_URL env var).
    # For local verification without a PostgreSQL server, SQLite can be set explicitly.
    DATABASE_URL: str = "postgresql+psycopg://medguard:medguard@localhost:5432/medguard"
    FALLBACK_SQLITE_URL: str = f"sqlite:///{(BASE_DIR / 'data' / 'medguard.db').as_posix()}"
    ALLOW_SQLITE_FALLBACK: bool = True

    JWT_SECRET_KEY: str = "dev-medguard-change-in-production-32bytes-min-secret"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 120

    # Base64-encoded 32-byte key for AES-256-GCM key wrapping; derived deterministically in dev if unset
    MASTER_ENCRYPTION_KEY: str = ""

    TESSERACT_CMD: str = ""
    UPLOAD_DIR: str = str(BASE_DIR / "encrypted_storage")
    SYNTHETIC_DIR: str = str(BASE_DIR / "synthetic_reports")
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    def get_master_key_bytes(self) -> bytes:
        """Return a 32-byte AES-256 master key."""
        if self.MASTER_ENCRYPTION_KEY:
            raw = base64.urlsafe_b64decode(self.MASTER_ENCRYPTION_KEY.encode("utf-8"))
            if len(raw) == 32:
                return raw
            return hashlib.sha256(raw).digest()
        # Persistent local dev key stored with restricted permissions in data/
        key_file = BASE_DIR / "data" / ".master.key"
        key_file.parent.mkdir(parents=True, exist_ok=True)
        if key_file.exists():
            stored = key_file.read_text(encoding="utf-8").strip()
            raw = base64.urlsafe_b64decode(stored.encode("utf-8"))
            if len(raw) == 32:
                return raw
        new_key = os.urandom(32)
        key_file.write_text(base64.urlsafe_b64encode(new_key).decode("utf-8"), encoding="utf-8")
        return new_key


@lru_cache
def get_settings() -> Settings:
    return Settings()
