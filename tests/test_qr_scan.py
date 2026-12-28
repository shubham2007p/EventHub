from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def create_organizer_and_token() -> str:
    """Helper to sign up and log in a unique organizer, returning their JWT."""
    email = f"org_{uuid4().hex}@example.com"
    password = "StrongPassword123!"

    signup_res = client.post(
        "/auth/signup",
        json={"name": "Checkin Organizer", "email": email, "password": password},
    )
    assert signup_res.status_code in (200, 201)

    login_res = client.post(
        "/auth/login",
        json={"email": email, "password": password},
    )
    assert login_res.status_code == 200
    return login_res.json()["access_token"]


def create_event_and_ticket(owner_token: str, capacity: int = 5) -> tuple[int, str]:
    """Helper to create an event for owner_token and register one guest, returning (event_id, ticket_token)."""
    event_res = client.post(
        "/events",
        json={
            "name": f"Door Event {uuid4().hex[:6]}",
            "starts_at": "2027-01-15T18:00:00Z",
            "venue": "Gate A",
            "capacity": capacity,
        },
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert event_res.status_code == 201
    event_id = event_res.json()["id"]

    reg_res = client.post(
        f"/events/{event_id}/registrations",
        json={"name": "Door Guest", "email": f"guest_{uuid4().hex}@example.com"},
    )
    assert reg_res.status_code == 201
    return event_id, reg_res.json()["ticket_token"]


def test_checkin_missing_or_invalid_jwt():
    owner_token = create_organizer_and_token()
    event_id, ticket_token = create_event_and_ticket(owner_token)

    # Missing Authorization header -> 401
    res_missing = client.post(
        f"/events/{event_id}/check-ins",
        json={"ticket_token": ticket_token},
    )
    assert res_missing.status_code == 401

    # Invalid JWT -> 401
    res_invalid = client.post(
        f"/events/{event_id}/check-ins",
        json={"ticket_token": ticket_token},
        headers={"Authorization": "Bearer invalid.jwt.token"},
    )
    assert res_invalid.status_code == 401


def test_checkin_missing_event():
    owner_token = create_organizer_and_token()

    res = client.post(
        "/events/99999999/check-ins",
        json={"ticket_token": "any_token_here"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res.status_code == 404


def test_checkin_wrong_owner_forbidden():
    owner_a_token = create_organizer_and_token()
    owner_b_token = create_organizer_and_token()

    event_id, ticket_token = create_event_and_ticket(owner_a_token)

    # Organizer B tries to scan a ticket for Organizer A's event -> 403
    res = client.post(
        f"/events/{event_id}/check-ins",
        json={"ticket_token": ticket_token},
        headers={"Authorization": f"Bearer {owner_b_token}"},
    )
    assert res.status_code == 403


def test_checkin_unknown_or_different_event_token():
    owner_token = create_organizer_and_token()
    event_a_id, _ = create_event_and_ticket(owner_token)
    _, event_b_ticket = create_event_and_ticket(owner_token)

    # 1. Completely unknown token -> 404
    res_unknown = client.post(
        f"/events/{event_a_id}/check-ins",
        json={"ticket_token": f"fake_{uuid4().hex}"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_unknown.status_code == 404

    # 2. Valid token belonging to Event B scanned at Event A -> 404
    res_wrong_event = client.post(
        f"/events/{event_a_id}/check-ins",
        json={"ticket_token": event_b_ticket},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_wrong_event.status_code == 404


def test_checkin_success_and_duplicate_rejected_without_overwriting():
    owner_token = create_organizer_and_token()
    event_id, ticket_token = create_event_and_ticket(owner_token)

    # First scan succeeds -> 200 OK with checked_in_at set
    first_res = client.post(
        f"/events/{event_id}/check-ins",
        json={"ticket_token": ticket_token},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert first_res.status_code == 200
    first_data = first_res.json()
    assert first_data["ticket_token"] == ticket_token
    assert first_data["checked_in_at"] is not None
    original_timestamp = first_data["checked_in_at"]

    # Second scan of the same ticket -> 409 Conflict
    second_res = client.post(
        f"/events/{event_id}/check-ins",
        json={"ticket_token": ticket_token},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert second_res.status_code == 409

    # Verify original checked_in_at timestamp was NOT overwritten
    # (You can also check via a DB query if desired; here we confirm via SQLAlchemy)
    from sqlalchemy import select
    from app.database import engine
    from app.model import Registration

    with engine.connect() as conn:
        row = conn.execute(
            select(Registration.checked_in_at).where(Registration.ticket_token == ticket_token)
        ).scalar_one()
        with engine.connect() as conn:
            row = conn.execute(
            select(Registration.checked_in_at).where(Registration.ticket_token == ticket_token)
        ).scalar_one()
        assert row is not None
        assert row.isoformat().replace("+00:00", "Z") == original_timestamp.replace("+00:00", "Z")

        assert row.isoformat().replace("+00:00", "Z") == original_timestamp.replace("+00:00", "Z")


def test_checkin_concurrency_simultaneous_scans():
    owner_token = create_organizer_and_token()
    event_id, ticket_token = create_event_and_ticket(owner_token)

    def attempt_scan() -> int:
        with TestClient(app) as thread_client:
            res = thread_client.post(
                f"/events/{event_id}/check-ins",
                json={"ticket_token": ticket_token},
                headers={"Authorization": f"Bearer {owner_token}"},
            )
            return res.status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        f1 = executor.submit(attempt_scan)
        f2 = executor.submit(attempt_scan)
        status_codes = sorted([f1.result(), f2.result()])

    assert status_codes == [200, 409]
