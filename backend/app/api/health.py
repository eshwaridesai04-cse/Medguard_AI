from fastapi import APIRouter, Response, status

from app.core.config import get_settings
from app.database.connection import check_database_health
from app.schemas.health import DatabaseHealthStatus, HealthResponse, RootResponse

router = APIRouter(tags=["Health & Status"])


@router.get("/", response_model=RootResponse, status_code=status.HTTP_200_OK)
def read_root() -> RootResponse:
    """Root welcome endpoint confirming the MedGuard AI backend server is running."""
    return RootResponse(
        message="Welcome to MedGuard AI Backend",
        status="running",
    )


@router.get(
    "/health",
    response_model=HealthResponse,
    responses={
        200: {"description": "Application is running (healthy or degraded if database is unconfigured)."},
        503: {"description": "Database is configured but unavailable."},
    },
)
def read_health(response: Response) -> HealthResponse:
    """
    Check application health and PostgreSQL connectivity.
    - Returns 200 with status='healthy' when configured and connected.
    - Returns 200 with status='degraded' when database is not yet configured.
    - Returns 503 with status='unhealthy' when database is configured but unreachable.
    """
    settings = get_settings()
    db_check = check_database_health()

    if db_check.connected:
        app_status = "healthy"
        response.status_code = status.HTTP_200_OK
    elif not db_check.configured:
        app_status = "degraded"
        response.status_code = status.HTTP_200_OK
    else:
        app_status = "unhealthy"
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return HealthResponse(
        status=app_status,
        service=settings.APP_NAME,
        version=settings.APP_VERSION,
        environment=settings.APP_ENV,
        database=DatabaseHealthStatus(
            configured=db_check.configured,
            connected=db_check.connected,
            status=db_check.status,
            detail=db_check.detail,
        ),
        disclaimer="Academic prototype only; not a certified medical diagnostic or document-authentication product.",
    )
