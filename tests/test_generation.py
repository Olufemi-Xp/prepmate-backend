import io
from fastapi.testclient import TestClient

from app.main import app
try:
    from backend.tests.test_health_and_security import create_mock_jwt
except ModuleNotFoundError:
    from tests.test_health_and_security import create_mock_jwt

client = TestClient(app)


def test_generate_requires_auth():
    """Verify generate endpoint rejects unauthenticated requests with HTTP 401."""
    response = client.post("/api/v1/generate", data={"grade_level": "primary_4_6"})
    assert response.status_code == 401
    assert response.json()["status"] == "error"


def test_generate_invalid_grade():
    """Verify invalid grade levels are rejected with HTTP 422."""
    token = create_mock_jwt()
    headers = {"Authorization": f"Bearer {token}"}
    response = client.post(
        "/api/v1/generate",
        data={"grade_level": "university_year_1", "custom_context": "Physics of waves"},
        headers=headers,
    )
    assert response.status_code == 422
    assert "Invalid grade_level" in response.json()["error"]


def test_generate_missing_source_material():
    """Verify request with neither file nor text is rejected with HTTP 422."""
    token = create_mock_jwt()
    headers = {"Authorization": f"Bearer {token}"}
    response = client.post(
        "/api/v1/generate",
        data={"grade_level": "primary_4_6", "custom_context": ""},
        headers=headers,
    )
    assert response.status_code == 422
    assert "Must provide an input source" in response.json()["error"]


def test_generate_with_text_context():
    """Verify generation works with text notes and returns the 4 structured modules."""
    test_user_id = "d0000000-0000-0000-0000-000000000001"
    token = create_mock_jwt(user_id=test_user_id)
    headers = {"Authorization": f"Bearer {token}"}

    payload = {
        "grade_level": "primary_4_6",
        "input_type": "text",
        "custom_context": "Photosynthesis and how plants convert sunlight into energy.",
    }

    response = client.post("/api/v1/generate", data=payload, headers=headers)
    assert response.status_code == 200

    data = response.json()
    assert data["status"] == "success"
    plan = data["data"]

    assert plan["user_id"] == test_user_id
    assert plan["grade_level"] == "primary_4_6"
    assert plan["input_type"] == "text"
    assert "title" in plan and len(plan["title"]) > 0
    assert "lesson_note" in plan and len(plan["lesson_note"]) > 0
    assert "summary" in plan and len(plan["summary"]) > 0
    assert "class_exercise" in plan and len(plan["class_exercise"]) > 0
    assert "assignment" in plan and len(plan["assignment"]) > 0


def test_generate_with_image_upload():
    """Verify generation accepts image file upload and records image metadata."""
    token = create_mock_jwt()
    headers = {"Authorization": f"Bearer {token}"}

    fake_image_bytes = b"fake-jpeg-image-binary-content-12345"
    files = {
        "file": ("textbook_page.jpg", io.BytesIO(fake_image_bytes), "image/jpeg"),
    }
    payload = {
        "grade_level": "secondary_1_3",
        "input_type": "image",
        "custom_context": "Chapter 4: Cell Biology",
    }

    response = client.post("/api/v1/generate", data=payload, files=files, headers=headers)
    assert response.status_code == 200

    data = response.json()
    assert data["status"] == "success"
    plan = data["data"]

    assert plan["input_type"] == "image"
    assert plan["grade_level"] == "secondary_1_3"
    assert plan["input_metadata"]["filename"] == "textbook_page.jpg"
    assert plan["input_metadata"]["mime_type"] == "image/jpeg"
    assert plan["input_metadata"]["size_bytes"] == len(fake_image_bytes)

