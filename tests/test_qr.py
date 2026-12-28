from uuid import uuid4
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def create_valid_ticket_token() -> str:
    """Helper to sign up an organizer, create an event, register a guest, and return a real ticket_token."""
    org_email = f"org_{uuid4().hex}@example.com"
    password = "StrongPassword123!"

    signup_res = client.post(
        "/auth/signup",
        json={"name": "QR Test Organizer", "email": org_email, "password": password},
    )
    assert signup_res.status_code in (200, 201)

    login_res = client.post(
        "/auth/login",
        json={"email": org_email, "password": password},
    )
    assert login_res.status_code == 200
    token = login_res.json()["access_token"]

    event_res = client.post(
        "/events",
        json={
            "name": f"QR Event {uuid4().hex[:6]}",
            "starts_at": "2027-01-15T18:00:00Z",
            "venue": "Main Hall",
            "capacity": 10,
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert event_res.status_code == 201
    event_id = event_res.json()["id"]

    reg_res = client.post(
        f"/events/{event_id}/registrations",
        json={"name": "QR Guest", "email": f"guest_{uuid4().hex}@example.com"},
    )
    assert reg_res.status_code == 201
    return reg_res.json()["ticket_token"]


def test_get_ticket_qr_success():
    ticket_token = create_valid_ticket_token()

    res = client.get(f"/tickets/{ticket_token}/qr")
    assert res.status_code == 200
    assert res.headers["content-type"] == "image/png"
    assert len(res.content) > 0
    assert res.content.startswith(b"\x89PNG")


def test_get_ticket_qr_missing_token():
    res = client.get(f"/tickets/nonexistent_{uuid4().hex}/qr")
    assert res.status_code == 404


