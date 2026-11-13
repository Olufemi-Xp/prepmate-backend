"""Export endpoints for DOCX and PDF lesson plan downloads.
"""

import re
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse

from app.core.security import AuthenticatedUser, get_current_user
from app.schemas.export import ExportPlanRequest
from app.services.export_service import generate_docx, generate_pdf

router = APIRouter(prefix="/export", tags=["Export"])


def _sanitize_filename(title: str) -> str:
    """Sanitize title for safe Content-Disposition filename header."""
    clean = re.sub(r"[^\w\s-]", "", title).strip()
    clean = re.sub(r"[-\s]+", "_", clean)
    return clean[:50] or "PrepMate_Lesson_Plan"


@router.post(
    "/docx",
    summary="Export lesson plan as Microsoft Word (.docx)",
    response_description="Binary DOCX stream",
)
async def export_plan_docx(
    request: ExportPlanRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    """Generate and stream a professionally formatted DOCX file for the lesson plan."""
    try:
        buffer = generate_docx(request)
        filename = f"{_sanitize_filename(request.title)}.docx"
        
        return StreamingResponse(
            buffer,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Access-Control-Expose-Headers": "Content-Disposition",
            },
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to generate DOCX document: {str(e)}",
        )


@router.post(
    "/pdf",
    summary="Export lesson plan as PDF document",
    response_description="Binary PDF stream",
)
async def export_plan_pdf(
    request: ExportPlanRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    """Generate and stream a print-ready PDF file for the lesson plan."""
    try:
        buffer = generate_pdf(request)
        filename = f"{_sanitize_filename(request.title)}.pdf"

        return StreamingResponse(
            buffer,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Access-Control-Expose-Headers": "Content-Disposition",
            },
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to generate PDF document: {str(e)}",
        )
