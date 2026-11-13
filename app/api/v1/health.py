from datetime import datetime, timezone
from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.core.config import settings
from app.schemas.common import APIResponseEnvelope

router = APIRouter(prefix="/health", tags=["health"])


class HealthData(BaseModel):
    service: str = Field(default="PrepMate API", description="Service name")
    status: str = Field(default="healthy", description="Current system operational status")
    version: str = Field(default="1.0.0", description="API version")
    environment: str = Field(default="development", description="Environment mode")
    timestamp: str = Field(..., description="UTC ISO-8601 timestamp of health check")


@router.get(
    "",
    response_model=APIResponseEnvelope[HealthData],
    summary="Health Check",
    description="Returns backend server health and operational status.",
)
async def check_health() -> APIResponseEnvelope[HealthData]:
    health_info = HealthData(
        service=settings.PROJECT_NAME,
        status="healthy",
        version=settings.VERSION,
        environment=settings.ENVIRONMENT,
        timestamp=datetime.now(timezone.utc).isoformat(),
    )
    return APIResponseEnvelope[HealthData](
        status="success",
        data=health_info,
        error=None,
    )

