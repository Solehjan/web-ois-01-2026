from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.db import SessionDep, violated_constraint
from app.models import Event, Registration, User
from app.schemas import ErrorResponse, RegistrationCreate, RegistrationRead

router = APIRouter(prefix="/api/events/{event_id}/registrations", tags=["Записи"])

NOT_FOUND = {404: {"model": ErrorResponse, "description": "Мероприятие или запись не найдены"}}
CONFLICT = {
    409: {
        "model": ErrorResponse,
        "description": "Нарушено бизнес-правило (BR-2, BR-3, BR-4, BR-5)",
    }
}


@router.post(
    "",
    response_model=RegistrationRead,
    status_code=status.HTTP_201_CREATED,
    responses={**NOT_FOUND, **CONFLICT},
    summary="Записаться на мероприятие",
)
def register(event_id: int, payload: RegistrationCreate, session: SessionDep):
    """Записывает студента на мероприятие (BR-2, BR-3, BR-4)."""
    event = session.get(Event, event_id, with_for_update=True)
    if event is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Мероприятие не найдено")
    if session.get(User, payload.user_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Пользователь не найден")

    if event.status != "published":
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Запись открыта только на опубликованные мероприятия"
        )
    if event.starts_at <= datetime.now(timezone.utc):
        raise HTTPException(status.HTTP_409_CONFLICT, "Мероприятие уже началось")

    active = select(func.count()).select_from(Registration).where(
        Registration.event_id == event_id, Registration.status == "active"
    )
    if session.scalar(active.where(Registration.user_id == payload.user_id)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Студент уже записан на это мероприятие")
    if session.scalar(active) >= event.capacity:
        raise HTTPException(status.HTTP_409_CONFLICT, "Свободных мест нет")

    registration = Registration(event_id=event_id, user_id=payload.user_id)
    session.add(registration)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if violated_constraint(exc) == "registrations_one_active":
            raise HTTPException(
                status.HTTP_409_CONFLICT, "Студент уже записан на это мероприятие"
            ) from exc
        raise
    return registration


@router.delete(
    "/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={**NOT_FOUND, **CONFLICT},
    summary="Отменить запись",
)
def cancel_registration(event_id: int, user_id: int, session: SessionDep):
    """BR-5: отменить запись можно до начала мероприятия; строка остаётся со статусом cancelled."""
    event = session.get(Event, event_id)
    if event is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Мероприятие не найдено")

    registration = session.scalars(
        select(Registration).where(
            Registration.event_id == event_id,
            Registration.user_id == user_id,
            Registration.status == "active",
        )
    ).first()
    if registration is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Активная запись не найдена")

    if event.starts_at <= datetime.now(timezone.utc):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Нельзя отменить запись: мероприятие уже началось"
        )

    registration.status = "cancelled"
    session.commit()