from fastapi import APIRouter, Depends

from app.api.v1.health import router as health_router
from app.api.v1.generate import router as generate_router
from app.api.v1.export import router as export_router
from app.core.security import get_current_user, AuthenticatedUser
from app.schemas.common import APIResponseEnvelope

api_router = APIRouter()

# Health check routes
api_router.include_router(health_router)

# AI Generation routes
api_router.include_router(generate_router)

# Export routes (DOCX & PDF)
api_router.include_router(export_router)


# Authenticated user verification endpoint (used to verify gateway JWT authorization)
@api_router.get(
    "/auth-check",
    response_model=APIResponseEnvelope[dict],
    summary="Auth Gateway Verification",
    description="Validates that the caller has provided a valid, unexpired Supabase JWT.",
    tags=["auth"],
)
async def check_auth_gateway(
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> APIResponseEnvelope[dict]:
    return APIResponseEnvelope[dict](
        status="success",
        data={
            "user_id": current_user.id,
            "email": current_user.email,
            "role": current_user.role,
        },
        error=None,
    )

