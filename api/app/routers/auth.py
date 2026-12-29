import math
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Request, Response, status
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from app.auth import CurrentUser
from app.db import SessionDep, violated_constraint
from app.models import AuthSession, LoginAttempt, User
from app.schemas import (
    ChangePasswordRequest,
    ErrorResponse,
    LoginRequest,
    RegisterRequest,
    UserRead,
)
from app.security import (
    COOKIE_SECURE,
    SESSION_COOKIE,
    SESSION_TTL,
    hash_password,
    new_session_token,
    token_digest,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["Вход"])

UNAUTHORIZED = {401: {"model": ErrorResponse, "description": "Не выполнен вход"}}
MAX_FAILED_ATTEMPTS = 5
ATTEMPT_WINDOW = timedelta(minutes=15)


def format_minutes(n: int) -> str:
    if 11 <= n % 100 <= 14:
        return f"{n} минут"
    if n % 10 == 1:
        return f"{n} минуту"
    if 2 <= n % 10 <= 4:
        return f"{n} минуты"
    return f"{n} минут"


@router.post(
    "/register",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"model": ErrorResponse, "description": "Email уже зарегистрирован"}},
    summary="Регистрация студента",
)
def register(payload: RegisterRequest, session: SessionDep):
    user = User(
        email=payload.email,
        full_name=payload.full_name,
        password_hash=hash_password(payload.password),
    )
    session.add(user)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if violated_constraint(exc) == "users_email_key":
            raise HTTPException(status.HTTP_409_CONFLICT, "Этот email уже зарегистрирован") from exc
        raise
    return user


@router.post(
    "/login",
    response_model=UserRead,
    responses={
        401: {"model": ErrorResponse, "description": "Неверный логин или пароль"},
        429: {"model": ErrorResponse, "description": "Слишком много неудачных попыток входа"},
    },
    summary="Вход",
)
def login(payload: LoginRequest, response: Response, session: SessionDep):
    normalized_email = payload.email.strip().lower()
    now = datetime.now(timezone.utc)
    cutoff = now - ATTEMPT_WINDOW

    recent_attempts = session.scalars(
        select(LoginAttempt.created_at)
        .where(
            LoginAttempt.email == normalized_email,
            LoginAttempt.created_at >= cutoff,
        )
        .order_by(LoginAttempt.created_at.asc())
    ).all()

    if len(recent_attempts) >= MAX_FAILED_ATTEMPTS:
        retry_at = recent_attempts[-MAX_FAILED_ATTEMPTS] + ATTEMPT_WINDOW
        remaining_seconds = max(1, (retry_at - now).total_seconds())
        minutes_left = max(1, math.ceil(remaining_seconds / 60))
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"Слишком много попыток, попробуйте через {format_minutes(minutes_left)}",
        )

    user = session.scalars(
        select(User).where(func.lower(User.email) == normalized_email)
    ).first()
    if not verify_password(user.password_hash if user else None, payload.password) or not user.is_active:
        session.add(LoginAttempt(email=normalized_email))
        session.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Неверный email или пароль")

    token = new_session_token()
    session.add(
        AuthSession(
            token_hash=token_digest(token),
            user=user,
            expires_at=now + SESSION_TTL,
        )
    )
    session.commit()

    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(SESSION_TTL.total_seconds()),
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="lax",
    )

    return user


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=UNAUTHORIZED,
    summary="Выход",
)
def logout(request: Request, response: Response, user: CurrentUser, session: SessionDep):
    token = request.cookies.get(SESSION_COOKIE, "")
    session.execute(delete(AuthSession).where(AuthSession.token_hash == token_digest(token)))
    session.commit()
    response.delete_cookie(SESSION_COOKIE, httponly=True, secure=COOKIE_SECURE, samesite="lax")


@router.post(
    "/password",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        **UNAUTHORIZED,
        400: {"model": ErrorResponse, "description": "Старый пароль неверен"},
    },
    summary="Смена пароля",
)
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    user: CurrentUser,
    session: SessionDep,
):
    if not verify_password(user.password_hash, payload.old_password):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Старый пароль неверен")

    user.password_hash = hash_password(payload.new_password)
    current_hash = token_digest(request.cookies.get(SESSION_COOKIE, ""))
    session.execute(
        delete(AuthSession).where(
            AuthSession.user_id == user.id,
            AuthSession.token_hash != current_hash,
        )
    )
    session.commit()


@router.get("/me", response_model=UserRead, responses=UNAUTHORIZED, summary="Кто я")
def me(user: CurrentUser):
    return user