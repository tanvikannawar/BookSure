import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

import jwt
from dotenv import load_dotenv
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import (
    HTTPAuthorizationCredentials,
    HTTPBearer,
)
from jwt.exceptions import InvalidTokenError
from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    field_validator,
)
from pwdlib import PasswordHash
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from database import engine


load_dotenv(Path(__file__).resolve().parent / ".env")

JWT_SECRET = os.environ.get("JWT_SECRET", "")

if len(JWT_SECRET) < 32:
    raise RuntimeError(
        "JWT_SECRET must contain at least 32 characters in backend/.env"
    )

JWT_ALGORITHM = "HS256"
JWT_ISSUER = "booksure-api"
TOKEN_MINUTES = 30

password_hasher = PasswordHash.recommended()

DUMMY_PASSWORD_HASH = password_hasher.hash(
    "dummy-password-for-timing-comparison"
)

bearer_scheme = HTTPBearer(auto_error=False)

router = APIRouter(
    prefix="/auth",
    tags=["Authentication"],
)


class RegisterRequest(BaseModel):
    # Reject unexpected fields, including a client-supplied role.
    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=1, max_length=100)
    email: EmailStr = Field(max_length=254)
    password: str = Field(min_length=12, max_length=128)

    @field_validator("full_name")
    @classmethod
    def validate_name(cls, value: str):
        value = value.strip()

        if not value:
            raise ValueError("Full name cannot be blank")

        return value


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr = Field(max_length=254)
    password: str = Field(min_length=1, max_length=128)


def authentication_error():
    return HTTPException(
        status_code=401,
        detail="Invalid credentials or expired login",
        headers={"WWW-Authenticate": "Bearer"},
    )


def public_user(user):
    return {
        "id": str(user["id"]),
        "full_name": user["full_name"],
        "email": user["email"],
        "role": user["role"],
        "created_at": user["created_at"],
    }


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(
        bearer_scheme
    ),
):
    if (
        credentials is None
        or credentials.scheme.lower() != "bearer"
    ):
        raise authentication_error()

    try:
        payload = jwt.decode(
            credentials.credentials,
            JWT_SECRET,
            algorithms=[JWT_ALGORITHM],
            issuer=JWT_ISSUER,
            options={
                "require": ["sub", "exp", "iat", "iss"],
            },
        )

        user_id = UUID(payload["sub"])

    except (InvalidTokenError, ValueError, TypeError, KeyError):
        raise authentication_error()

    # Read the current role from the database on every request.
    # A role change therefore applies without issuing a new token.
    with engine.connect() as connection:
        user = connection.execute(
            text("""
                SELECT
                    id, full_name, email, role, created_at
                FROM users
                WHERE id = :user_id
            """),
            {"user_id": user_id},
        ).mappings().first()

    if user is None:
        raise authentication_error()

    return dict(user)


def require_organiser(user=Depends(get_current_user)):
    if user["role"] != "organiser":
        raise HTTPException(
            status_code=403,
            detail="Organiser access required",
        )

    return user


@router.post("/register", status_code=201)
def register(request: RegisterRequest):
    user_id = uuid4()
    email = str(request.email).lower()

    hashed_password = password_hasher.hash(
        request.password
    )

    try:
        with engine.begin() as connection:
            user = connection.execute(
                text("""
                    INSERT INTO users (
                        id, full_name, email,
                        password_hash, role
                    )
                    VALUES (
                        :id, :full_name, :email,
                        :password_hash, 'customer'
                    )
                    RETURNING
                        id, full_name, email,
                        role, created_at
                """),
                {
                    "id": user_id,
                    "full_name": request.full_name,
                    "email": email,
                    "password_hash": hashed_password,
                },
            ).mappings().one()

            response = public_user(user)

    except IntegrityError as error:
        if getattr(error.orig, "sqlstate", None) == "23505":
            raise HTTPException(
                status_code=409,
                detail="An account with this email already exists",
            ) from None

        raise

    return response


@router.post("/login")
def login(request: LoginRequest):
    email = str(request.email).lower()

    with engine.connect() as connection:
        user = connection.execute(
            text("""
                SELECT
                    id, full_name, email, role,
                    password_hash, created_at
                FROM users
                WHERE LOWER(email) = :email
            """),
            {"email": email},
        ).mappings().first()

    stored_hash = (
        user["password_hash"]
        if user is not None
        else DUMMY_PASSWORD_HASH
    )

    password_valid = password_hasher.verify(
        request.password,
        stored_hash,
    )

    if user is None or not password_valid:
        raise authentication_error()

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=TOKEN_MINUTES)

    access_token = jwt.encode(
        {
            "sub": str(user["id"]),
            "iat": now,
            "exp": expires_at,
            "iss": JWT_ISSUER,
        },
        JWT_SECRET,
        algorithm=JWT_ALGORITHM,
    )

    return {
        "access_token": access_token,
        "token_type": "bearer",
        "expires_in": TOKEN_MINUTES * 60,
        "user": public_user(user),
    }


@router.get("/me")
def me(user=Depends(get_current_user)):
    return public_user(user)