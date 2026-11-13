"""Comprehensive End-to-End User Journey API Test.

Validates the full backend flow:
1. Health Check & Environment readiness
2. JWT Authentication verification
3. AI Lesson Generation (Vision/Text input -> 4 modules)
4. Document Compilation & Export (DOCX & PDF binaries)
"""

from fastapi.testclient import TestClient

from app.main import app
try:
    from backend.tests.test_health_and_security import create_mock_jwt
except ModuleNotFoundError:
    from tests.test_health_and_security import create_mock_jwt

client = TestClient(app)


def test_full_user_journey_e2e():
    # Step 1: Health check
    health_resp = client.get("/api/v1/health")
    assert health_resp.status_code == 200
    assert health_resp.json()["data"]["status"] == "healthy"

    # Step 2: Authenticated user gateway verification
    test_user_id = "e2e00000-0000-0000-0000-000000000001"
    token = create_mock_jwt(user_id=test_user_id, email="teacher.e2e@prepmate.app")
    headers = {"Authorization": f"Bearer {token}"}

    auth_resp = client.get("/api/v1/auth-check", headers=headers)
    assert auth_resp.status_code == 200
    assert auth_resp.json()["data"]["user_id"] == test_user_id

    # Step 3: Lesson Plan Generation with multi-modal context
    payload = {
        "grade_level": "primary_4_6",
        "input_type": "text",
        "custom_context": "Properties of matter: solids, liquids, and gases for elementary students.",
    }

    gen_resp = client.post("/api/v1/generate", data=payload, headers=headers)
    assert gen_resp.status_code == 200
    plan_data = gen_resp.json()["data"]
    assert plan_data["user_id"] == test_user_id
    assert plan_data["grade_level"] == "primary_4_6"
    assert len(plan_data["title"]) > 0
    assert len(plan_data["lesson_note"]) > 0
    assert len(plan_data["summary"]) > 0
    assert len(plan_data["class_exercise"]) > 0
    assert len(plan_data["assignment"]) > 0

    # Step 4: Export to Word (.docx)
    export_payload = {
        "plan_id": plan_data["id"],
        "title": plan_data["title"],
        "grade_level": plan_data["grade_level"],
        "lesson_note": plan_data["lesson_note"],
        "summary": plan_data["summary"],
        "class_exercise": plan_data["class_exercise"],
        "assignment": plan_data["assignment"],
    }

    docx_resp = client.post("/api/v1/export/docx", json=export_payload, headers=headers)
    assert docx_resp.status_code == 200
    assert "wordprocessingml.document" in docx_resp.headers["content-type"]
    assert len(docx_resp.content) > 1000

    # Step 5: Export to PDF (.pdf)
    pdf_resp = client.post("/api/v1/export/pdf", json=export_payload, headers=headers)
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert pdf_resp.content.startswith(b"%PDF-")
    assert len(pdf_resp.content) > 1000
