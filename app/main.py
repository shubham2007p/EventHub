from datetime import UTC, datetime, timedelta, timezone
import os
import secrets
import qrcode
from io import BytesIO
from fastapi.middleware.cors import CORSMiddleware

from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

import jwt
from fastapi import Depends, FastAPI, HTTPException, status, Response
from pydantic import BaseModel, EmailStr, Field 
from pwdlib import PasswordHash
from sqlalchemy import insert, select, text, update
from sqlalchemy.exc import IntegrityError
from dotenv import load_dotenv
from app.database import engine
from app.model import User , Event , Registration
from app.email import send_ticket_email

app = FastAPI()

raw_origins = os.getenv("CORS_ORIGINS","http://127.0.0.1:5500,http://localhost:5500")
allowed_origins = [origin.strip() for origin in raw_origins.split(",") if origin.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

SECRET_KEY = os.environ["JWT_SECRET"].strip()
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60

password_hash = PasswordHash.recommended()

security = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return password_hash.verify(plain_password, hashed_password)


def create_access_token(user_id: int) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    payload = {"sub": str(user_id), "exp": expire}
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


class UserCreate(BaseModel):
    name: str
    email: EmailStr
    password: str = Field(min_length=8)


class UserLogin(BaseModel):
    email: EmailStr
    password: str


@app.get("/health")
def health_check():
    try:
        with engine.connect() as conn:
            result = conn.execute(text("SELECT 'hello there'")).scalar()
            if result == "hello there":
                return {"connection": "Successful"}
            return {"connection": "Failure"}
    except Exception:
        raise HTTPException(status_code=503, detail="bad connection request")


@app.post("/auth/signup", status_code=status.HTTP_201_CREATED)
def signup(user: UserCreate):
    normalized_email = user.email.strip().lower()
    hashed = hash_password(user.password)

    stmt = (
        insert(User)
        .values(name=user.name, email=normalized_email, password_hash=hashed)
        .returning(User.id, User.name, User.email)
    )

    try:
        with engine.connect() as conn:
            result = conn.execute(stmt)
            conn.commit()
            return result.mappings().one()
    except IntegrityError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="email already registered",
        )


@app.post("/auth/login")
def login(credentials: UserLogin):
    normalized_email = credentials.email.strip().lower()

    stmt = select(User).where(User.email == normalized_email)

    with engine.connect() as conn:
        user = conn.execute(stmt).mappings().first()

    if not user or not verify_password(credentials.password, user["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    token = create_access_token(user_id=user["id"])
    return {"access_token": token, "token_type": "bearer"}

class EventCreate(BaseModel):
    name : str = Field(min_length=3)
    capacity: int = Field(gt=0)
    starts_at : datetime
    venue : str = Field(min_length=3)

def jwt_verify_user(creds: HTTPAuthorizationCredentials | None = Depends(security)):
    if creds is None:
        raise HTTPException(status_code=401, detail= "missing token")
    token = creds.credentials
    try:
        decoded_token = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id = int(decoded_token["sub"])
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="invalid token")

    return user_id

@app.post("/events", status_code=201)
def create_event(event_details: EventCreate, user_id: int = Depends(jwt_verify_user)):
    normalize_name = event_details.name.strip()
    normalize_venue = event_details.venue.strip()

    stmt = (
        insert(Event).
        values(owner_id=user_id, name= normalize_name, starts_at=event_details.starts_at, capacity=event_details.capacity, seats_left=event_details.capacity, venue=normalize_venue).returning(Event)
    )

    with engine.connect() as conn:
        result = conn.execute(stmt)
        conn.commit()
        return result.mappings().one()

    


    
@app.get("/events/{id}")
def get_event(id: int):
    stmt = select(Event).where(Event.id == id)

    with engine.connect() as conn:
        result = conn.execute(stmt).mappings().first()
        if result is not None:
            return result
        else:
            raise HTTPException(status_code=404, detail="No Such event")

class UserRegister(BaseModel):
    name : str =  Field(max_length=30)
    email : EmailStr


@app.post("/events/{id}/registrations", status_code=201)
def registration(user: UserRegister, id: int):
    seat_check_update = (
        update(Event)
        .where(Event.id == id, Event.seats_left > 0)
        .values(seats_left=Event.seats_left - 1)
        .returning(Event.name, Event.starts_at, Event.venue)
    )
    register = (
        insert(Registration)
        .values(
            event_id=id,
            name=user.name,
            email=user.email.strip().lower(),
            ticket_token=secrets.token_urlsafe(32),
        )
        .returning(Registration)
    )
    event_check = select(Event).where(Event.id == id)

    with engine.connect() as conn:
        try:
            event_row = conn.execute(seat_check_update).mappings().first()
            if event_row is not None:
                detail = conn.execute(register).mappings().first()
                conn.commit()
            else:
                event = conn.execute(event_check).scalar_one_or_none()
                if event is None:
                    raise HTTPException(status_code=404, detail="no such event exits")
                else:
                    raise HTTPException(status_code=409, detail="No seats left pal")
        except IntegrityError:
            conn.rollback()
            raise HTTPException(status_code=409, detail="Already register")

    # Transaction is committed—send email gracefully without risking seat rollback
    assert detail is not None
    send_ticket_email(
        to_email=detail["email"],
        guest_name=detail["name"],
        event_name=event_row["name"],
        starts_at=str(event_row["starts_at"]),
        venue=event_row["venue"],
        ticket_token=detail["ticket_token"],
    )
    return detail


@app.get("/tickets/{ticket_token}/qr", status_code=200)
def show_ticket(ticket_token : str ):
    ticket_check = (
        select(Registration).where(Registration.ticket_token == ticket_token)
    )
    with engine.connect() as conn:
        result = conn.execute(ticket_check).scalar_one_or_none()
        if result == None:
            raise HTTPException(status_code=404, detail="wrong Token")

        
    ticket = qrcode.QRCode()
    ticket.add_data(ticket_token)
    ticket_qr = ticket.make_image()
    buffer = BytesIO()
    ticket_qr.save(buffer, "PNG")
    return Response(content=buffer.getvalue(), media_type="image/png")




class ticket(BaseModel):
    ticket_token: str
    

@app.post("/events/{id}/check-ins")
def checkin(id: int,  book: ticket , owner_id:int = Depends(jwt_verify_user),):
    check = (
        select(Event).where(Event.id == id,Event.owner_id ==owner_id,)
    )
    event_check = (
        select(Event).where(Event.id == id)
    )
    guest_in = (
        update(Registration).where(Registration.event_id == id , Registration.ticket_token == book.ticket_token, Registration.checked_in_at.is_(None)).values(checked_in_at=datetime.now(timezone.utc)).returning(Registration)

    )
    with engine.connect() as conn:
        event = conn.execute(event_check).mappings().first()
        if event is None:
            raise HTTPException(status_code=404 , detail="No such event exits")
        else:
            if event["owner_id"] != owner_id:
                raise HTTPException(status_code=403, detail="This isnt your event, as owner")

        check_in = conn.execute(guest_in).mappings().first()
        if check_in is not None:
            conn.commit()
            return check_in
        else:
            existing = conn.execute(select(Registration).where(Registration.event_id == id, Registration.ticket_token == book.ticket_token)).mappings().first()
            if existing is None:
                raise HTTPException(status_code=404, detail="INVALID ticket for this EVENT")
            else:
                raise HTTPException(status_code=409, detail="Already checked IN")
    
        
            

    
