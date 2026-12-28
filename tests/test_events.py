import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.database import engine
from app.main import app
from app.model import Event, User

client = TestClient(app)

TEST_EMAIL = "pytest_event_owner@example.com"
TEST_PASSWORD = "StrongPassword123!"
TEST_NAME = "Event Owner"


@pytest.fixture(autouse=True)
def clean_test_data():
    """Remove test events and user before and after each test."""
    def _cleanup():
        with engine.begin() as conn:
            user_id = conn.execute(
                select(User.id).where(User.email == TEST_EMAIL)
            ).scalar()
            if user_id is not None:
                conn.execute(delete(Event).where(Event.owner_id == user_id))
                conn.execute(delete(User).where(User.id == user_id))

    _cleanup()
    yield
    _cleanup()


def get_auth_headers() -> tuple[dict[str, str], int]:
    signup_res = client.post(
        "/auth/signup",
        json={"name": TEST_NAME, "email": TEST_EMAIL, "password": TEST_PASSWORD},
    )
    user_id = signup_res.json()["id"]

    login_res = client.post(
        "/auth/login",
        json={"email": TEST_EMAIL, "password": TEST_PASSWORD},
    )
    token = login_res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}, user_id


def test_create_event_unauthenticated_returns_401():
    res = client.post(
        "/events",
        json={
            "name": "Unauthorized Event",
            "starts_at": "2026-12-30T18:00:00Z",
            "venue": "Main Hall",
            "capacity": 50,
        },
    )
    assert res.status_code == 401


def test_create_event_invalid_token_returns_401():
    res = client.post(
        "/events",
        headers={"Authorization": "Bearer completely.fake.token"},
        json={
            "name": "Fake Token Event",
            "starts_at": "2026-12-30T18:00:00Z",
            "venue": "Main Hall",
            "capacity": 50,
        },
    )
    assert res.status_code == 401


def test_create_event_success_and_owner_from_jwt():
    headers, user_id = get_auth_headers()

    # Even if a client tries to pass a spoofed owner_id, it must be ignored
    res = client.post(
        "/events",
        headers=headers,
        json={
            "name": "Tech Conference",
            "starts_at": "2026-12-30T18:00:00Z",
            "venue": "Grand Auditorium",
            "capacity": 120,
            "owner_id": 999999,
        },
    )
    assert res.status_code == 201
    data = res.json()

    assert data["name"] == "Tech Conference"
    assert data["venue"] == "Grand Auditorium"
    assert data["capacity"] == 120
    assert data["seats_left"] == 120
    assert data["owner_id"] == user_id
    assert data["owner_id"] != 999999


def test_create_event_invalid_capacity_returns_422():
    headers, _ = get_auth_headers()

    for bad_capacity in [0, -10]:
        res = client.post(
            "/events",
            headers=headers,
            json={
                "name": "Invalid Capacity Event",
                "starts_at": "2026-12-30T18:00:00Z",
                "venue": "Room 101",
                "capacity": bad_capacity,
            },
        )
        assert res.status_code == 422


def test_get_event_by_id_200_and_404():
    headers, _ = get_auth_headers()

    create_res = client.post(
        "/events",
        headers=headers,
        json={
            "name": "Public Launch Party",
            "starts_at": "2026-12-30T18:00:00Z",
            "venue": "Rooftop Lounge",
            "capacity": 75,
        },
    )
    event_id = create_res.json()["id"]

    # Public GET without auth headers should return 200
    get_res = client.get(f"/events/{event_id}")
    assert get_res.status_code == 200
    assert get_res.json()["id"] == event_id
    assert get_res.json()["name"] == "Public Launch Party"

    # Non-existent ID should return 404
    missing_res = client.get("/events/99999999")
    assert missing_res.status_code == 404
