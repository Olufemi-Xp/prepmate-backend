from datetime import datetime, timezone, timedelta
import jwt
import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app

client = TestClient(app)


def create_mock_jwt(
    user_id: str = "d0000000-0000-0000-0000-000000000001",
    email: str = "teacher@prepmate.test",
    role: str = "authenticated",
    expires_in_seconds: int = 3600,
) -> str:
    """Helper to generate a mock Supabase JWT token signed with the test secret."""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "email": email,
        "role": role,
        "aud": "authenticated",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=expires_in_seconds)).timestamp()),
    }
    return jwt.encode(payload, settings.SUPABASE_JWT_SECRET, algorithm="HS256")


def test_root_endpoint():
    """Verify root endpoint returns API descriptor and success envelope."""
    response = client.get("/")
    assert response.status_code == 200
    json_data = response.json()
    assert json_data["status"] == "success"
    assert json_data["data"]["service"] == settings.PROJECT_NAME
    assert json_data["error"] is None


def test_health_check_endpoint():
    """Verify health check endpoint returns 200 and healthy status."""
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    json_data = response.json()
    assert json_data["status"] == "success"
    assert json_data["data"]["status"] == "healthy"
    assert json_data["data"]["service"] == settings.PROJECT_NAME
    assert json_data["data"]["version"] == settings.VERSION
    assert "timestamp" in json_data["data"]
    assert json_data["error"] is None


def test_auth_check_missing_token():
    """Verify protected route rejects requests without Authorization header with HTTP 401."""
    response = client.get("/api/v1/auth-check")
    assert response.status_code == 401
    json_data = response.json()
    assert json_data["status"] == "error"
    assert "Missing Authorization header" in json_data["error"]
    assert json_data["data"] is None


def test_auth_check_invalid_token():
    """Verify protected route rejects requests with an invalid/tampered token with HTTP 401."""
    headers = {"Authorization": "Bearer fake.invalid.jwt.token"}
    response = client.get("/api/v1/auth-check", headers=headers)
    assert response.status_code == 401
    json_data = response.json()
    assert json_data["status"] == "error"
    assert "Invalid authentication token" in json_data["error"]


def test_auth_check_expired_token():
    """Verify protected route rejects expired tokens with HTTP 401."""
    expired_token = create_mock_jwt(expires_in_seconds=-3600)
    headers = {"Authorization": f"Bearer {expired_token}"}
    response = client.get("/api/v1/auth-check", headers=headers)
    assert response.status_code == 401
    json_data = response.json()
    assert json_data["status"] == "error"
    assert "Authentication token has expired" in json_data["error"]


def test_auth_check_valid_token():
    """Verify protected route accepts valid Supabase JWT and injects authenticated user."""
    test_user_id = "d0000000-0000-0000-0000-000000000001"
    test_email = "teacher@prepmate.test"
    valid_token = create_mock_jwt(user_id=test_user_id, email=test_email)

    headers = {"Authorization": f"Bearer {valid_token}"}
    response = client.get("/api/v1/auth-check", headers=headers)
    assert response.status_code == 200
    json_data = response.json()
    assert json_data["status"] == "success"
    assert json_data["data"]["user_id"] == test_user_id
    assert json_data["data"]["email"] == test_email
    assert json_data["data"]["role"] == "authenticated"
    assert json_data["error"] is None

