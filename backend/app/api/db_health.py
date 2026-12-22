from fastapi import APIRouter, Response, status

from app.database.connection import get_database_diagnostics
from app.schemas.health import DatabaseDiagnosticsResponse

router = APIRouter(prefix="/api/db", tags=["Database Diagnostics"])


@router.get(
    "/health",
    response_model=DatabaseDiagnosticsResponse,
    responses={
        200: {"description": "Database is connected and diagnostics retrieved."},
        503: {"description": "Database is unconfigured or unavailable."},
    },
)
def read_database_diagnostics(response: Response) -> DatabaseDiagnosticsResponse:
    """
    Developer-friendly database diagnostics:
    reports PostgreSQL connection status, safe database name, Alembic migration version,
    table count, table names, and sanitized error state without exposing credentials
    or patient medical data.
    """
    diag = get_database_diagnostics()
    if diag.connection_status == "connected":
        response.status_code = status.HTTP_200_OK
    else:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return DatabaseDiagnosticsResponse(
        connection_status=diag.connection_status,
        dialect=diag.dialect,
        database_name=diag.database_name,
        runtime_role=diag.runtime_role,
        bypass_rls=diag.bypass_rls,
        migration_version=diag.migration_version,
        table_count=diag.table_count,
        tables=diag.tables,
        operation_status=diag.operation_status,
        error=diag.error,
    )
