from fastapi import APIRouter

from app.auth import CurrentUser
from app.deps import UowDep
from app.errors import Forbidden
from app.outbox import MAX_ATTEMPTS
from app.schemas import ErrorResponse, OutboxStats

router = APIRouter(prefix="/api/admin", tags=["Администрирование"])


@router.get(
    "/outbox-stats",
    response_model=OutboxStats,
    responses={
        401: {"model": ErrorResponse, "description": "Не выполнен вход"},
        403: {"model": ErrorResponse, "description": "Доступ только для администратора"},
    },
    summary="Состояние очереди исходящих писем",
)
def outbox_stats(user: CurrentUser, uow: UowDep):
    if user.role != "admin":
        raise Forbidden("Доступ только для администратора")
    return uow.outbox.stats(MAX_ATTEMPTS)