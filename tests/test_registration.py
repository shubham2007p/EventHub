from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
from fastapi.testclient import TestClient
from app.main import app  # Adjust if your FastAPI app is in a different file (e.g., app.main)

client = TestClient(app)


def create_test_event(capacity: int) -> int:
    """Helper to sign up a unique organizer, log in, and create an event."""
    email = f"org_{uuid4().hex}@example.com"
    password = "StrongPassword123!"

    signup_res = client.post(
        "/auth/signup",
        json={"name": "Test Organizer", "email": email, "password": password},
    )
    assert signup_res.status_code in (200, 201)

    login_res = client.post(
        "/auth/login",
        json={"email": email, "password": password},
    )
    assert login_res.status_code == 200
    token = login_res.json()["access_token"]

    event_res = client.post(
        "/events",
        json={
            "name": f"Event {uuid4().hex[:6]}",
            "starts_at": "2027-01-15T18:00:00Z",
            "venue": "Main Hall",
            "capacity": capacity,
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert event_res.status_code == 201
    return event_res.json()["id"]


def test_register_success():
    event_id = create_test_event(capacity=3)

    res = client.post(
        f"/events/{event_id}/registrations",
        json={"name": "Alice", "email": "alice@example.com"},
    )
    assert res.status_code == 201

    data = res.json()
    assert data["event_id"] == event_id
    assert data["name"] == "Alice"
    assert data["email"] == "alice@example.com"
    assert isinstance(data["ticket_token"], str)
    assert len(data["ticket_token"]) > 0

    # Verify seats_left decremented from 3 to 2
    event_res = client.get(f"/events/{event_id}")
    assert event_res.json()["seats_left"] == 2


def test_register_missing_event():
    res = client.post(
        "/events/99999999/registrations",
        json={"name": "Bob", "email": "bob@example.com"},
    )
    assert res.status_code == 404


def test_register_event_full():
    event_id = create_test_event(capacity=1)

    # First guest takes the only seat
    res1 = client.post(
        f"/events/{event_id}/registrations",
        json={"name": "Guest One", "email": "guest1@example.com"},
    )
    assert res1.status_code == 201

    # Second guest should be rejected with 409 Conflict
    res2 = client.post(
        f"/events/{event_id}/registrations",
        json={"name": "Guest Two", "email": "guest2@example.com"},
    )
    assert res2.status_code == 409

    # Verify seats_left remains 0
    event_res = client.get(f"/events/{event_id}")
    assert event_res.json()["seats_left"] == 0


def test_register_duplicate_email_no_seat_corruption():
    event_id = create_test_event(capacity=3)

    res1 = client.post(
        f"/events/{event_id}/registrations",
        json={"name": "Alice", "email": "alice@example.com"},
    )
    assert res1.status_code == 201

    # Duplicate email (testing uppercase too to verify email normalization)
    res2 = client.post(
        f"/events/{event_id}/registrations",
        json={"name": "Alice Again", "email": "ALICE@example.com"},
    )
    assert res2.status_code == 409

    # Crucial: seats_left must be 2 (not 1), proving rollback undid the decrement
    event_res = client.get(f"/events/{event_id}")
    assert event_res.json()["seats_left"] == 2


def test_register_concurrency_last_seat():
    event_id = create_test_event(capacity=1)

    def attempt_register(guest_payload: dict) -> int:
        # Use a separate TestClient per thread so both requests run concurrently
        with TestClient(app) as thread_client:
            res = thread_client.post(
                f"/events/{event_id}/registrations",
                json=guest_payload,
            )
            return res.status_code

    guest_a = {"name": "Racer A", "email": f"a_{uuid4().hex}@example.com"}
    guest_b = {"name": "Racer B", "email": f"b_{uuid4().hex}@example.com"}

    with ThreadPoolExecutor(max_workers=2) as executor:
        future_a = executor.submit(attempt_register, guest_a)
        future_b = executor.submit(attempt_register, guest_b)
        status_codes = sorted([future_a.result(), future_b.result()])

    # Exactly one request must win (201) and one must fail (409)
    assert status_codes == [201, 409]

    # seats_left must end at 0, never -1
    event_res = client.get(f"/events/{event_id}")
    assert event_res.json()["seats_left"] == 0

def test_register_triggers_ticket_email(monkeypatch):
    sent_emails = []

    def fake_send_ticket_email(**kwargs):
        sent_emails.append(kwargs)

    monkeypatch.setattr("app.main.send_ticket_email", fake_send_ticket_email)

    event_id = create_test_event(capacity=3)
    res = client.post(
        f"/events/{event_id}/registrations",
        json={"name": "Email Guest", "email": "emailguest@example.com"},
    )
    assert res.status_code == 201
    data = res.json()

    # Verify email sender was called once with matching guest & ticket_token
    assert len(sent_emails) == 1
    assert sent_emails[0]["to_email"] == "emailguest@example.com"
    assert sent_emails[0]["guest_name"] == "Email Guest"
    assert sent_emails[0]["ticket_token"] == data["ticket_token"]


def test_register_succeeds_even_if_email_fails(monkeypatch):
    def broken_send_ticket_email(**kwargs):
        # Simulate send_ticket_email catching/handling internal provider failure
        # or test resilience when Brevo HTTP call raises an error
        raise httpx.ConnectError("Brevo unreachable")

    # Patch httpx.post inside app.email so the real send_ticket_email error-handling runs
    import httpx
    monkeypatch.setattr("app.email.httpx.post", broken_send_ticket_email)
    monkeypatch.setenv("BREVO_API_KEY", "fake-key")
    monkeypatch.setenv("BREVO_SENDER_EMAIL", "sender@example.com")

    event_id = create_test_event(capacity=2)
    res = client.post(
        f"/events/{event_id}/registrations",
        json={"name": "Resilient Guest", "email": "resilient@example.com"},
    )

    # Registration must still succeed with 201 Created and seat stays decremented
    assert res.status_code == 201
    event_res = client.get(f"/events/{event_id}")
    assert event_res.json()["seats_left"] == 1
