import os
import secrets
from functools import lru_cache
from pathlib import Path
from typing import Optional
from urllib.parse import quote_plus, urlparse

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


def _ensure_windows_libpq_on_path() -> None:
    """
    On Windows, prefer the pure-Python psycopg wrapper backed by PostgreSQL's
    signed system libpq.dll so App Control policies do not block psycopg_binary.
    """
    if os.name != "nt":
        return
    os.environ.setdefault("PSYCOPG_IMPL", "python")
    current_path = os.environ.get("PATH", "")
    for ver in ("18", "17", "16", "15"):
        candidate = rf"C:\Program Files\PostgreSQL\{ver}\bin"
        if Path(candidate).exists() and candidate not in current_path:
            os.environ["PATH"] = candidate + os.pathsep + current_path
            current_path = os.environ["PATH"]


_ensure_windows_libpq_on_path()

_PLACEHOLDER_VALUES = {
    "",
    "your_postgres_username",
    "your_postgres_password",
    "replace-with-a-strong-random-secret-key",
}

# Ephemeral runtime fallback key generated per process ONLY when SECRET_KEY is omitted in local dev
_EPHEMERAL_DEV_SECRET = secrets.token_urlsafe(48)


class Settings(BaseSettings):
    """Application settings loaded strictly from environment variables or backend/.env."""

    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "MedGuard AI Backend"
    APP_VERSION: str = "0.2.0-phase2"
    APP_ENV: str = "development"
    DEBUG: bool = False

    # PostgreSQL configuration (no hardcoded passwords or real credentials)
    POSTGRES_HOST: str = ""
    POSTGRES_PORT: int = 5432
    POSTGRES_DB: str = ""
    POSTGRES_USER: str = ""
    POSTGRES_PASSWORD: str = ""

    # Optional full SQLAlchemy connection URL overrides:
    # - DATABASE_URL: least-privilege runtime application role (e.g. medguard_app)
    # - MIGRATION_DATABASE_URL: privileged role used strictly by Alembic migrations
    DATABASE_URL: Optional[str] = None
    MIGRATION_DATABASE_URL: Optional[str] = None

    # Security settings (loaded from environment; never hardcoded)
    SECRET_KEY: str = ""
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    MAX_FAILED_LOGIN_ATTEMPTS: int = 5
    LOGIN_ATTEMPT_WINDOW_MINUTES: int = 15
    LOGIN_LOCKOUT_MINUTES: int = 15
    # 32-byte AES-256-GCM encryption key (base64/urlsafe-base64 or 64-char hex), strictly from env
    REPORT_ENCRYPTION_KEY: str = ""
    PRIVATE_STORAGE_DIR: str = str(BACKEND_DIR / "private_storage")
    MAX_REPORT_UPLOAD_BYTES: int = 10 * 1024 * 1024
    TESSERACT_CMD: str = ""
    OCR_LOW_CONFIDENCE_THRESHOLD: float = 70.0
    PRIVATE_MODEL_DIR: str = str(BACKEND_DIR / "private_models")
    PRIVATE_DATASET_DIR: str = str(BACKEND_DIR / "private_datasets")
    SIMILAR_DOCUMENT_THRESHOLD: float = 0.88
    TREND_SIGNIFICANT_PCT_CHANGE: float = 15.0
    TREND_CONSECUTIVE_ALERT_COUNT: int = 2
    TRANSLATION_PROVIDER: str = "curated"  # curated | external_http
    TRANSLATION_API_URL: str = ""
    TRANSLATION_API_KEY: str = ""
    ALLOW_EXTERNAL_TRANSLATION: bool = False
    HEALTH_ASSISTANT_PROVIDER: str = "curated_rule_kb"  # curated_rule_kb | unconfigured
    HEALTH_ASSISTANT_MAX_MESSAGE_CHARS: int = 1000
    CORS_ORIGINS: str = Field(default="http://localhost:5173,http://127.0.0.1:5173")

    @property
    def is_database_configured(self) -> bool:
        """Return True only when explicit non-placeholder DB configuration is provided."""
        if self.DATABASE_URL and self.DATABASE_URL.strip():
            return True
        required = (self.POSTGRES_HOST, self.POSTGRES_DB, self.POSTGRES_USER, self.POSTGRES_PASSWORD)
        return all(v.strip() not in _PLACEHOLDER_VALUES for v in required)

    @property
    def effective_database_url(self) -> Optional[str]:
        """Build the SQLAlchemy PostgreSQL URL from environment settings without storing secrets in code."""
        if self.DATABASE_URL and self.DATABASE_URL.strip():
            return self.DATABASE_URL.strip()
        if not self.is_database_configured:
            return None
        user = quote_plus(self.POSTGRES_USER.strip())
        password = quote_plus(self.POSTGRES_PASSWORD.strip())
        host = self.POSTGRES_HOST.strip()
        db_name = self.POSTGRES_DB.strip()
        return f"postgresql+psycopg://{user}:{password}@{host}:{self.POSTGRES_PORT}/{db_name}"

    @property
    def effective_migration_database_url(self) -> Optional[str]:
        """Return privileged Alembic migration URL if configured, else fall back to runtime URL."""
        if self.MIGRATION_DATABASE_URL and self.MIGRATION_DATABASE_URL.strip():
            return self.MIGRATION_DATABASE_URL.strip()
        return self.effective_database_url

    @property
    def safe_database_name(self) -> Optional[str]:
        """Return only the configured database name (never host credentials or passwords)."""
        if self.DATABASE_URL and self.DATABASE_URL.strip():
            parsed = urlparse(self.DATABASE_URL.strip())
            return parsed.path.lstrip("/") or None
        if self.POSTGRES_DB and self.POSTGRES_DB.strip() not in _PLACEHOLDER_VALUES:
            return self.POSTGRES_DB.strip()
        return None

    @property
    def effective_jwt_secret(self) -> str:
        """Return configured SECRET_KEY, or an ephemeral runtime key in non-production."""
        if self.SECRET_KEY and self.SECRET_KEY.strip() not in _PLACEHOLDER_VALUES:
            return self.SECRET_KEY.strip()
        if self.APP_ENV.lower() == "production":
            raise RuntimeError("SECRET_KEY must be configured in production.")
        return _EPHEMERAL_DEV_SECRET

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
