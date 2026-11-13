from typing import Optional
from pydantic import BaseModel, Field


class ExportPlanRequest(BaseModel):
    """Payload sent by client to export a lesson plan into DOCX or PDF."""
    plan_id: Optional[str] = Field(default=None, description="Optional UUID of the plan")
    title: str = Field(..., description="Lesson plan topic title")
    grade_level: str = Field(default="primary_4_6", description="Grade tier enum string")
    lesson_note: str = Field(..., description="Module 1: Lesson Note")
    summary: str = Field(..., description="Module 2: Summary")
    class_exercise: str = Field(..., description="Module 3: Class Exercise")
    assignment: str = Field(..., description="Module 4: Assignment")

