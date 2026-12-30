import logging
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Request, Response, status
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from app.auth import CurrentUser
from app.db import SessionDep, violated_constraint
from app.models import AuthSession, User
from app.schemas import ErrorResponse, LoginRequest, RegisterRequest, UserRead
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
logger = logging.getLogger("app.auth")

UNAUTHORIZED = {401: {"model": ErrorResponse, "description": "Не выполнен вход"}}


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
    responses={401: {"model": ErrorResponse, "description": "Неверный логин или пароль"}},
    summary="Вход",
)
def login(payload: LoginRequest, response: Response, session: SessionDep):
    normalized_email = payload.email.strip().lower()
    user = session.scalars(
        select(User).where(func.lower(User.email) == normalized_email)
    ).first()
    if not verify_password(user.password_hash if user else None, payload.password) or not user.is_active:
        logger.warning(
            "Неудачный вход: email=%s",
            normalized_email,
            extra={"action": "login_failed", "email": normalized_email},
        )
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Неверный email или пароль")

    token = new_session_token()
    session.add(
        AuthSession(
            token_hash=token_digest(token),
            user=user,
            expires_at=datetime.now(timezone.utc) + SESSION_TTL,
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


@router.get("/me", response_model=UserRead, responses=UNAUTHORIZED, summary="Кто я")
def me(user: CurrentUser):
    return user
