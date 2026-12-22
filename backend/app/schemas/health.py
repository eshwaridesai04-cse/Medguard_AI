from typing import Optional
from pydantic import BaseModel


class RootResponse(BaseModel):
    message: str
    status: str


class DatabaseHealthStatus(BaseModel):
    configured: bool
    connected: bool
    status: str
    detail: str


class HealthResponse(BaseModel):
    status: str
    service: str
    version: str
    environment: str
    database: DatabaseHealthStatus
    disclaimer: str


class DatabaseDiagnosticsResponse(BaseModel):
    """Developer diagnostics response; never includes credentials or medical records."""

    connection_status: str
    dialect: Optional[str] = None
    database_name: Optional[str] = None
    runtime_role: Optional[str] = None
    bypass_rls: Optional[bool] = None
    migration_version: Optional[str] = None
    table_count: int
    tables: list[str]
    operation_status: str
    error: Optional[str] = None
