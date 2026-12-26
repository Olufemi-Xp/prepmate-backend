import uuid
from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, Form, File, UploadFile, HTTPException, status

from app.core.config import settings
from app.core.security import get_current_user, AuthenticatedUser
from app.schemas.common import APIResponseEnvelope
from app.schemas.generation import (
    LessonPlanResponse,
    GradeLevelType,
    InputTypeType,
)
from app.services.openai_service import openai_service

router = APIRouter(prefix="/generate", tags=["generate"])

VALID_GRADE_LEVELS = {"primary_1_3", "primary_4_6", "secondary_1_3", "secondary_4_6"}
VALID_INPUT_TYPES = {"image", "pdf", "text"}
MAX_IMAGE_BYTES = 10 * 1024 * 1024  # 10MB
MAX_PDF_BYTES = 15 * 1024 * 1024    # 15MB


@router.post(
    "",
    response_model=APIResponseEnvelope[LessonPlanResponse],
    status_code=status.HTTP_200_OK,
    summary="Generate 4-Module Lesson Plan",
    description="Analyzes uploaded textbook photo, PDF, or text prompt and returns structured lesson plan modules.",
)
async def generate_lesson_plan_endpoint(
    grade_level: str = Form(..., description="Target grade level tier"),
    input_type: str = Form("text", description="Source modality: image, pdf, or text"),
    subject: Optional[str] = Form(None, description="Optional subject area (e.g. Mathematics, Basic Science)"),
    custom_context: Optional[str] = Form(None, description="Optional teacher prompt or topic notes"),
    file: Optional[UploadFile] = File(None, description="Optional uploaded textbook photo or PDF"),
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> APIResponseEnvelope[LessonPlanResponse]:
    # 1. Validate Enums
    if grade_level not in VALID_GRADE_LEVELS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid grade_level '{grade_level}'. Must be one of: {list(VALID_GRADE_LEVELS)}",
        )

    if input_type not in VALID_INPUT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid input_type '{input_type}'. Must be one of: {list(VALID_INPUT_TYPES)}",
        )

    # 2. Validate Source Material Exists
    cleaned_context = (custom_context or "").strip()
    cleaned_subject = (subject or "").strip()[:80]
    has_file = file is not None and bool(file.filename)
    has_text = len(cleaned_context) >= 5

    if not has_file and not has_text:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Must provide an input source: either an uploaded document or topic notes of at least 5 characters.",
        )

    # 3. Read and Validate File Payload
    file_bytes: Optional[bytes] = None
    file_mime_type: Optional[str] = None
    file_name: Optional[str] = None
    input_metadata: dict = {}

    if has_file and file:
        file_name = file.filename
        file_mime_type = (file.content_type or "application/octet-stream").lower().strip()
        file_bytes = await file.read()
        file_size = len(file_bytes)

        if file_size == 0:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="The uploaded file is empty (0 bytes). Please retake the photo or select another file.",
            )

        # Normalize MIME type from extension or magic bytes when client sends octet-stream
        if file_mime_type in ("application/octet-stream", "") or not (
            file_mime_type.startswith("image/") or file_mime_type == "application/pdf"
        ):
            lower_name = (file_name or "").lower()
            if lower_name.endswith((".jpg", ".jpeg")) or file_bytes.startswith(b"\xff\xd8\xff"):
                file_mime_type = "image/jpeg"
            elif lower_name.endswith(".png") or file_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
                file_mime_type = "image/png"
            elif lower_name.endswith(".webp") or (
                file_bytes.startswith(b"RIFF") and file_bytes[8:12] == b"WEBP"
            ):
                file_mime_type = "image/webp"
            elif lower_name.endswith(".pdf") or file_bytes.startswith(b"%PDF"):
                file_mime_type = "application/pdf"

        if file_mime_type.startswith("image/"):
            if file_size > MAX_IMAGE_BYTES:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail="Image file size exceeds the maximum limit of 10MB.",
                )
        elif file_mime_type == "application/pdf":
            if file_size > MAX_PDF_BYTES:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail="PDF file size exceeds the maximum limit of 15MB.",
                )

        input_metadata = {
            "filename": file_name,
            "mime_type": file_mime_type,
            "size_bytes": file_size,
        }

    # 4. Invoke AI Generation Service
    modules = await openai_service.generate_lesson_plan(
        grade_level=grade_level,  # type: ignore
        custom_context=cleaned_context,
        subject=cleaned_subject,
        file_bytes=file_bytes,
        file_mime_type=file_mime_type,
        file_name=file_name,
    )

    if cleaned_subject:
        input_metadata["subject"] = cleaned_subject
    if file_bytes and file_mime_type and file_mime_type.startswith("image/"):
        cleaned_url, original_url, cleanup_applied = openai_service.build_persisted_image_urls(
            file_bytes, file_mime_type
        )
        if cleaned_url:
            input_metadata["captured_image_url"] = cleaned_url
            input_metadata["image_cleanup_applied"] = cleanup_applied
        if original_url:
            input_metadata["original_image_url"] = original_url

    # 5. Build Database Record Model
    plan_id = str(uuid.uuid4())
    now_iso = datetime.now(timezone.utc).isoformat()

    plan_response = LessonPlanResponse(
        id=plan_id,
        user_id=current_user.id,
        title=modules.title,
        grade_level=grade_level,  # type: ignore
        input_type=input_type,    # type: ignore
        input_metadata=input_metadata,
        lesson_note=modules.lesson_note,
        summary=modules.summary,
        class_exercise=modules.class_exercise,
        assignment=modules.assignment,
        created_at=now_iso,
        updated_at=now_iso,
    )

    # 6. Optional Supabase Persistence (if Supabase credentials configured)
    if (
        settings.SUPABASE_URL
        and settings.SUPABASE_SERVICE_ROLE_KEY
        and "placeholder" not in settings.SUPABASE_URL
        and "your-project" not in settings.SUPABASE_URL
        and "your-supabase" not in settings.SUPABASE_SERVICE_ROLE_KEY
    ):
        try:
            from supabase import create_client
            client = create_client(settings.SUPABASE_URL, settings.SUPABASE_SERVICE_ROLE_KEY)
            client.table("lesson_plans").insert({
                "id": plan_id,
                "user_id": current_user.id,
                "title": modules.title,
                "grade_level": grade_level,
                "input_type": input_type,
                "input_metadata": input_metadata,
                "lesson_note": modules.lesson_note,
                "summary": modules.summary,
                "class_exercise": modules.class_exercise,
                "assignment": modules.assignment,
            }).execute()

            client.table("usage_logs").insert({
                "user_id": current_user.id,
                "action_type": "generate_plan",
                "metadata": {
                    "plan_id": plan_id,
                    "grade_level": grade_level,
                    "input_type": input_type,
                },
            }).execute()
        except Exception as db_err:
            # Non-blocking log to ensure user still receives their generated output
            import logging
            logging.getLogger("prepmate.db").warning(f"Failed to persist plan to Supabase: {db_err}")

    return APIResponseEnvelope[LessonPlanResponse](
        status="success",
        data=plan_response,
        error=None,
    )

