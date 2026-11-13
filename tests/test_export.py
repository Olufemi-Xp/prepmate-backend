import io
import docx
from fastapi.testclient import TestClient

from app.main import app
try:
    from backend.tests.test_health_and_security import create_mock_jwt
except ModuleNotFoundError:
    from tests.test_health_and_security import create_mock_jwt

client = TestClient(app)

SAMPLE_EXPORT_PAYLOAD = {
    "title": "Introduction to Photosynthesis & Plant Cells",
    "grade_level": "primary_4_6",
    "lesson_note": "## Overview\nPlants use sunlight, water, and CO2 to produce glucose and oxygen.\n\n### Key Concepts\n- Chlorophyll traps light energy\n- Stomata regulate gas exchange\n**Crucial rule:** Plants respire continuously.",
    "summary": "1. Photosynthesis converts solar energy to chemical energy.\n2. Oxygen is released as a vital byproduct.",
    "class_exercise": "1. What pigment makes leaves green?\n2. Name the two main inputs needed besides sunlight.",
    "assignment": "Write a 5-sentence paragraph describing what would happen to Earth's atmosphere if all green plants disappeared.",
}


def test_export_docx_requires_auth():
    """Verify DOCX export rejects unauthenticated requests with HTTP 401."""
    response = client.post("/api/v1/export/docx", json=SAMPLE_EXPORT_PAYLOAD)
    assert response.status_code == 401


def test_export_pdf_requires_auth():
    """Verify PDF export rejects unauthenticated requests with HTTP 401."""
    response = client.post("/api/v1/export/pdf", json=SAMPLE_EXPORT_PAYLOAD)
    assert response.status_code == 401


def test_export_docx_success():
    """Verify valid request returns a downloadable DOCX document binary."""
    token = create_mock_jwt()
    headers = {"Authorization": f"Bearer {token}"}

    response = client.post("/api/v1/export/docx", json=SAMPLE_EXPORT_PAYLOAD, headers=headers)
    assert response.status_code == 200
    assert "application/vnd.openxmlformats-officedocument.wordprocessingml.document" in response.headers["content-type"]
    assert "Content-Disposition" in response.headers
    assert "Introduction_to_Photosynthesis_Plant_Cells.docx" in response.headers["Content-Disposition"]

    # Verify DOCX binary content can be parsed by python-docx
    doc = docx.Document(io.BytesIO(response.content))
    doc_text = " ".join([p.text for p in doc.paragraphs])
    assert "Introduction to Photosynthesis" in doc_text
    assert "Module 1: Lesson Note" in doc_text
    assert "Module 4: Assignment" in doc_text
    assert "Chlorophyll traps light energy" in doc_text


def test_export_pdf_success():
    """Verify valid request returns a valid downloadable PDF binary."""
    token = create_mock_jwt()
    headers = {"Authorization": f"Bearer {token}"}

    response = client.post("/api/v1/export/pdf", json=SAMPLE_EXPORT_PAYLOAD, headers=headers)
    assert response.status_code == 200
    assert "application/pdf" in response.headers["content-type"]
    assert "Content-Disposition" in response.headers
    assert "Introduction_to_Photosynthesis_Plant_Cells.pdf" in response.headers["Content-Disposition"]

    # Verify PDF magic byte header
    assert response.content.startswith(b"%PDF-")
    assert len(response.content) > 1000  # Non-trivial PDF binary
