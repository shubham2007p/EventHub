import os
from datetime import datetime, timezone

import pytest
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.model import Event, Registration, User  # Update class names if yours differ

load_dotenv()


@pytest.fixture(scope="module")
def engine():
    url = os.environ["DATABASE_URL"].strip().strip('"').strip("'")
    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    return create_engine(url)


@pytest.fixture
def db_session(engine):
    """Wraps each test in a transaction and rolls it back afterward."""
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection)

    yield session

    session.close()
    transaction.rollback()
    connection.close()


def test_events_seats_left_check_constraint(db_session: Session):
    user = User(name="Org User", email="org@example.com", password_hash="hashed")
    db_session.add(user)
    db_session.flush()

    bad_event = Event(
        owner_id=user.id,
        name="Negative Seats Event",
        starts_at=datetime.now(timezone.utc),
        venue="Main Hall",
        capacity=10,
        seats_left=-1,
    )
    db_session.add(bad_event)

    with pytest.raises(IntegrityError):
        db_session.flush()


def test_registrations_duplicate_event_email_constraint(db_session: Session):
    user = User(name="Org User", email="org2@example.com", password_hash="hashed")
    db_session.add(user)
    db_session.flush()

    event = Event(
        owner_id=user.id,
        name="Tech Meetup",
        starts_at=datetime.now(timezone.utc),
        venue="Auditorium",
        capacity=50,
        seats_left=50,
    )
    db_session.add(event)
    db_session.flush()

    reg1 = Registration(
        event_id=event.id,
        name="Attendee One",
        email="same@example.com",
        ticket_token="token_1",
    )
    db_session.add(reg1)
    db_session.flush()

    reg2 = Registration(
        event_id=event.id,
        name="Attendee Duplicate",
        email="same@example.com",
        ticket_token="token_2",
    )
    db_session.add(reg2)

    with pytest.raises(IntegrityError):
        db_session.flush()
