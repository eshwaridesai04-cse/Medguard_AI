from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError

from app.api.auth import router as auth_router
from app.api.consents import router as consents_router
from app.api.db_health import router as db_health_router
from app.api.explanations import router as explanations_router
from app.api.extractions import router as extractions_router
from app.api.health import router as health_router
from app.api.health_assistant import router as health_assistant_router
from app.api.longitudinal import router as longitudinal_router
from app.api.medical_knowledge import router as medical_knowledge_router
from app.api.models_api import router as models_router
from app.api.patient import router as patient_router
from app.api.patient_guide import router as patient_guide_router
from app.api.privacy import router as privacy_router
from app.api.reminders import router as reminders_router
from app.api.reports import router as reports_router
from app.api.verification import router as verification_router
from app.api.voice_and_followups import router as voice_followups_router
from app.core.config import get_settings


def create_application() -> FastAPI:
    """
    Application factory for MedGuard AI Backend (Phase 2 Database & Integration).
    Database tables are managed exclusively via Alembic migrations and are never
    auto-created on startup.
    """
    settings = get_settings()

    application = FastAPI(
        title=settings.APP_NAME,
        description=(
            "MedGuard AI Backend (Phase 2) — "
            "Academic prototype for AI-powered medical report verification, "
            "longitudinal health tracking, and privacy protection."
        ),
        version=settings.APP_VERSION,
        docs_url="/docs",
        redoc_url="/redoc",
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.exception_handler(OperationalError)
    async def database_unavailable_exception_handler(request: Request, exc: OperationalError) -> JSONResponse:
        # Never expose raw SQLAlchemy/psycopg connection strings or credentials
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"detail": "Database is temporarily unavailable."},
        )

    @application.exception_handler(Exception)
    async def safe_unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        # Never expose raw exception messages, stack traces, or secrets in API responses
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "An unexpected internal error occurred."},
        )

    application.include_router(health_router)
    application.include_router(db_health_router)
    application.include_router(auth_router)
    application.include_router(patient_router)
    application.include_router(patient_guide_router)
    application.include_router(longitudinal_router)
    application.include_router(reports_router)
    application.include_router(extractions_router)
    application.include_router(verification_router)
    application.include_router(explanations_router)
    application.include_router(medical_knowledge_router)
    application.include_router(models_router)
    application.include_router(consents_router)
    application.include_router(privacy_router)
    application.include_router(reminders_router)
    application.include_router(voice_followups_router)
    application.include_router(health_assistant_router)
    return application


app = create_application()
