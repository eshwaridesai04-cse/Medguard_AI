from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import assistant, auth, privacy, reports, system, tracking
from app.core.config import get_settings
from app.core.database import get_session_factory, init_db
from app.demo.synthetic_generator import ensure_synthetic_assets_and_trusted_records


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    SessionLocal = get_session_factory()
    db = SessionLocal()
    try:
        ensure_synthetic_assets_and_trusted_records(db)
    finally:
        db.close()
    yield


settings = get_settings()
app = FastAPI(
    title="MUDGUARD AI API",
    description="AI-Based Medical Report Verification, Longitudinal Tracking & Privacy Protection System",
    version=settings.APP_VERSION,
    lifespan=lifespan,
)

origins = [o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(system.router)
app.include_router(auth.router)
app.include_router(reports.router)
app.include_router(tracking.router)
app.include_router(privacy.router)
app.include_router(assistant.router)
