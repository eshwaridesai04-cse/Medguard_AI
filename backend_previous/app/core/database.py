import logging
from pathlib import Path
from sqlalchemy import create_engine, text
from sqlalchemy.orm import declarative_base, sessionmaker

from app.core.config import get_settings

logger = logging.getLogger("medguard.database")

Base = declarative_base()

_active_db_backend = "unknown"
_engine = None
_SessionLocal = None


def _build_engine():
    global _active_db_backend
    settings = get_settings()
    primary_url = settings.DATABASE_URL

    if primary_url.startswith("sqlite"):
        Path(settings.UPLOAD_DIR).mkdir(parents=True, exist_ok=True)
        (Path(__file__).resolve().parents[2] / "data").mkdir(parents=True, exist_ok=True)
        _active_db_backend = "sqlite"
        return create_engine(primary_url, connect_args={"check_same_thread": False}, future=True)

    try:
        pg_engine = create_engine(primary_url, pool_pre_ping=True, future=True)
        with pg_engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        _active_db_backend = "postgresql"
        logger.info("Connected to PostgreSQL database.")
        return pg_engine
    except Exception as exc:
        if not settings.ALLOW_SQLITE_FALLBACK:
            raise RuntimeError(f"PostgreSQL connection failed and fallback disabled: {exc}") from exc
        logger.warning(
            "PostgreSQL unavailable (%s). Using local SQLite development database at %s.",
            exc,
            settings.FALLBACK_SQLITE_URL,
        )
        (Path(__file__).resolve().parents[2] / "data").mkdir(parents=True, exist_ok=True)
        _active_db_backend = "sqlite_dev_fallback"
        return create_engine(
            settings.FALLBACK_SQLITE_URL,
            connect_args={"check_same_thread": False},
            future=True,
        )


def get_engine():
    global _engine, _SessionLocal
    if _engine is None:
        _engine = _build_engine()
        _SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=_engine, future=True)
    return _engine


def get_session_factory():
    global _SessionLocal
    if _SessionLocal is None:
        get_engine()
    return _SessionLocal


def get_active_db_backend() -> str:
    if _engine is None:
        get_engine()
    return _active_db_backend


def init_db() -> None:
    """Create all database tables."""
    # Ensure all models are imported before create_all
    from app.models import user, report, privacy  # noqa: F401

    engine = get_engine()
    Base.metadata.create_all(bind=engine)


def get_db():
    """FastAPI dependency yielding a SQLAlchemy session."""
    SessionLocal = get_session_factory()
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
