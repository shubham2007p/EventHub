import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.database import engine
from app.main import app
from app.model import User

client = TestClient(app)

TEST_EMAIL = "pytest_organizer@example.com"
TEST_PASSWORD = "StrongPassword123!"
TEST_NAME = "Pytest Organizer"


@pytest.fixture(autouse=True)
def clean_test_user():
    """Remove the test user before and after each test so Neon stays clean."""
    with engine.begin() as conn:
        conn.execute(delete(User).where(User.email == TEST_EMAIL))
    yield
    with engine.begin() as conn:
        conn.execute(delete(User).where(User.email == TEST_EMAIL))


def test_signup_success():
    response = client.post(
        "/auth/signup",
        json={
            "name": TEST_NAME,
            "email": TEST_EMAIL,
            "password": TEST_PASSWORD,
        },
    )
    assert response.status_code == 201
    data = response.json()

    assert data["name"] == TEST_NAME
    assert data["email"] == TEST_EMAIL
    assert "id" in data
    assert "password" not in data
    assert "password_hash" not in data


def test_signup_duplicate_email_returns_409():
    payload = {
        "name": TEST_NAME,
        "email": TEST_EMAIL,
        "password": TEST_PASSWORD,
    }
    first = client.post("/auth/signup", json=payload)
    assert first.status_code == 201

    # Also test uppercase variant to verify email normalization catches duplicates
    duplicate_payload = {
        "name": "Another Name",
        "email": TEST_EMAIL.upper(),
        "password": "DifferentPassword123!",
    }
    second = client.post("/auth/signup", json=duplicate_payload)
    assert second.status_code == 409


def test_login_valid_credentials():
    client.post(
        "/auth/signup",
        json={
            "name": TEST_NAME,
            "email": TEST_EMAIL,
            "password": TEST_PASSWORD,
        },
    )

    response = client.post(
        "/auth/login",
        json={
            "email": TEST_EMAIL,
            "password": TEST_PASSWORD,
        },
    )
    assert response.status_code == 200
    data = response.json()

    assert "access_token" in data
    assert isinstance(data["access_token"], str)
    assert len(data["access_token"]) > 0
    assert data["token_type"] == "bearer"


def test_login_invalid_credentials_generic_401():
    client.post(
        "/auth/signup",
        json={
            "name": TEST_NAME,
            "email": TEST_EMAIL,
            "password": TEST_PASSWORD,
        },
    )

    wrong_email_res = client.post(
        "/auth/login",
        json={
            "email": "nonexistent_user@example.com",
            "password": TEST_PASSWORD,
        },
    )
    wrong_password_res = client.post(
        "/auth/login",
        json={
            "email": TEST_EMAIL,
            "password": "WrongPassword999!",
        },
    )

    assert wrong_email_res.status_code == 401
    assert wrong_password_res.status_code == 401
    # Verify both failure cases return the exact same message so attackers can't enumerate emails
    assert wrong_email_res.json()["detail"] == wrong_password_res.json()["detail"]
