import uuid
from dataclasses import dataclass
from typing import Generator, Optional

from fastapi import HTTPException, status
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


@dataclass(frozen=True)
class DatabaseHealthResult:
    """Structured database connectivity status without exposing credentials."""

    configured: bool
    connected: bool
    status: str  # connected | not_configured | unavailable
    detail: str


@dataclass(frozen=True)
class DatabaseDiagnosticsResult:
    """Developer-friendly database diagnostics excluding credentials and medical content."""

    connection_status: str  # connected | not_configured | unavailable
    dialect: Optional[str]
    database_name: Optional[str]
    runtime_role: Optional[str]
    bypass_rls: Optional[bool]
    migration_version: Optional[str]
    table_count: int
    tables: list[str]
    operation_status: str
    error: Optional[str]


_engine: Optional[Engine] = None
_SessionLocal: Optional[sessionmaker[Session]] = None
_cached_url: Optional[str] = None


def reset_database_engine() -> None:
    """Dispose and clear cached engine/session factory (useful in tests)."""
    global _engine, _SessionLocal, _cached_url
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _SessionLocal = None
    _cached_url = None


def get_engine() -> Optional[Engine]:
    """Return a lazily initialized SQLAlchemy Engine if database settings are configured."""
    global _engine, _SessionLocal, _cached_url
    settings = get_settings()
    db_url = settings.effective_database_url
    if not db_url:
        return None

    if _engine is not None and _cached_url == db_url:
        return _engine

    reset_database_engine()
    connect_args = {"check_same_thread": False} if db_url.startswith("sqlite") else {}
    _engine = create_engine(
        db_url,
        pool_pre_ping=True,
        pool_reset_on_return="rollback",
        connect_args=connect_args,
    )

    if db_url.startswith("postgresql"):
        @event.listens_for(_engine, "checkout")
        def _clear_rls_context_on_checkout(dbapi_conn, _conn_record, _conn_proxy) -> None:
            """Ensure pooled PostgreSQL connections always start with an empty RLS user context."""
            with dbapi_conn.cursor() as cur:
                cur.execute("SELECT set_config('app.current_user_id', '', false)")

        @event.listens_for(_engine, "checkin")
        def _clear_rls_context_on_checkin(dbapi_conn, _conn_record) -> None:
            """Clear any RLS user context before returning a connection to the pool."""
            try:
                with dbapi_conn.cursor() as cur:
                    cur.execute("SELECT set_config('app.current_user_id', '', false)")
                dbapi_conn.commit()
            except Exception:
                pass

    _SessionLocal = sessionmaker(autocommit=False, autoflush=False, expire_on_commit=False, bind=_engine)
    _cached_url = db_url
    return _engine


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a SQLAlchemy 2.0 session when database is configured."""
    engine = get_engine()
    if engine is None or _SessionLocal is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database is not configured.",
        )
    db = _SessionLocal()
    try:
        yield db
    finally:
        db.close()


def set_rls_user_context(db: Session, user_id: uuid.UUID) -> None:
    """
    Bind the authenticated user's UUID to PostgreSQL's transaction-local setting
    `app.current_user_id` so PostgreSQL Row-Level Security (RLS) policies enforce ownership.
    """
    bind = db.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        db.execute(
            text("SELECT set_config('app.current_user_id', :uid, true)"),
            {"uid": str(user_id)},
        )


def check_database_health() -> DatabaseHealthResult:
    """
    Execute a lightweight SELECT 1 check against the configured database.
    Never leaks connection strings, usernames, or passwords on failure.
    """
    settings = get_settings()
    if not settings.is_database_configured:
        return DatabaseHealthResult(
            configured=False,
            connected=False,
            status="not_configured",
            detail="PostgreSQL connection environment variables are not configured.",
        )

    try:
        engine = get_engine()
        if engine is None:
            return DatabaseHealthResult(
                configured=False,
                connected=False,
                status="not_configured",
                detail="Database URL is not configured.",
            )
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return DatabaseHealthResult(
            configured=True,
            connected=True,
            status="connected",
            detail="Database connection verified.",
        )
    except Exception:
        return DatabaseHealthResult(
            configured=True,
            connected=False,
            status="unavailable",
            detail="Database is configured but currently unreachable or driver unavailable.",
        )


def get_database_diagnostics() -> DatabaseDiagnosticsResult:
    """
    Inspect live database connectivity, Alembic migration version, and schema table count.
    Never exposes credentials or patient medical data.
    """
    settings = get_settings()
    db_name = settings.safe_database_name

    if not settings.is_database_configured:
        return DatabaseDiagnosticsResult(
            connection_status="not_configured",
            dialect=None,
            database_name=db_name,
            runtime_role=None,
            bypass_rls=None,
            migration_version=None,
            table_count=0,
            tables=[],
            operation_status="database_not_configured",
            error="PostgreSQL environment variables are not configured.",
        )

    try:
        engine = get_engine()
        if engine is None:
            return DatabaseDiagnosticsResult(
                connection_status="not_configured",
                dialect=None,
                database_name=db_name,
                runtime_role=None,
                bypass_rls=None,
                migration_version=None,
                table_count=0,
                tables=[],
                operation_status="database_not_configured",
                error="Database URL is not configured.",
            )

        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            dialect = conn.dialect.name
            runtime_role: Optional[str] = None
            bypass_rls: Optional[bool] = None
            if dialect == "postgresql":
                db_name = conn.execute(text("SELECT current_database()")).scalar() or db_name
                role_row = conn.execute(
                    text(
                        "SELECT current_user, rolbypassrls FROM pg_roles WHERE rolname = current_user"
                    )
                ).first()
                if role_row:
                    runtime_role = str(role_row[0])
                    bypass_rls = bool(role_row[1])

            inspector = inspect(conn)
            tables = sorted(inspector.get_table_names())

            migration_version: Optional[str] = None
            if "alembic_version" in tables:
                migration_version = conn.execute(
                    text("SELECT version_num FROM alembic_version LIMIT 1")
                ).scalar()

        return DatabaseDiagnosticsResult(
            connection_status="connected",
            dialect=dialect,
            database_name=db_name,
            runtime_role=runtime_role,
            bypass_rls=bypass_rls,
            migration_version=migration_version,
            table_count=len(tables),
            tables=tables,
            operation_status="operational" if migration_version else "connected_pending_migrations",
            error=None,
        )
    except Exception as exc:
        return DatabaseDiagnosticsResult(
            connection_status="unavailable",
            dialect=None,
            database_name=db_name,
            runtime_role=None,
            bypass_rls=None,
            migration_version=None,
            table_count=0,
            tables=[],
            operation_status="connection_failed",
            error=f"Database connection failed ({type(exc).__name__}).",
        )
