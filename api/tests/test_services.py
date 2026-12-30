from datetime import timedelta

import pytest

from app.errors import Conflict, Forbidden, NotFound
from app.models import Event
from app.services.auth import AuthService
from app.services.events import EventService
from app.services.registrations import RegistrationService
from app.uow import UnitOfWork
from tests.conftest import in_days
from tests.fakes import FakeClub, FakeEvent, FakeRoom, FakeUnitOfWork


@pytest.fixture
def uow(session):
    return UnitOfWork(session)


def fields(world, **changes) -> dict:
    return {
        "club_id": world["it"].id,
        "room_id": world["small"].id,
        "title": "Семинар",
        "description": "",
        "starts_at": in_days(2, 18),
        "ends_at": in_days(2, 20),
        "capacity": 2,
    } | changes


def test_room_capacity(uow, world):
    with pytest.raises(Conflict, match="вмещает 2 человек"):
        EventService(uow).check_rules(fields(world, capacity=3))


def test_room_overlap(uow, world, make_event):
    make_event(title="Занято", starts_at=in_days(2, 19), ends_at=in_days(2, 21))
    with pytest.raises(Conflict, match="занята: Занято"):
        EventService(uow).check_rules(fields(world))


def test_event_does_not_overlap_itself(uow, world, make_event):
    event = make_event(starts_at=in_days(2, 18), ends_at=in_days(2, 20))
    EventService(uow).check_rules(fields(world), event_id=event.id)


def test_foreign_club_is_forbidden(uow, world):
    with pytest.raises(Forbidden, match="не организатор клуба «IT»"):
        EventService(uow).create(world["gleb"], fields(world))


def test_hidden_event_is_not_found(uow, world, make_event):
    event = make_event(status="pending")
    with pytest.raises(NotFound):
        EventService(uow).get_visible(world["anna"], event.id)
    assert EventService(uow).get_visible(world["irina"], event.id).id == event.id


def test_register_twice(uow, world, make_event):
    event = make_event()
    service = RegistrationService(uow)
    service.register(world["anna"], event.id)
    with pytest.raises(Conflict, match="уже записаны"):
        service.register(world["anna"], event.id)


def test_constraint_becomes_conflict(uow, world, make_event):
    make_event(starts_at=in_days(2, 19), ends_at=in_days(2, 21))
    uow.events.add(Event(**fields(world), author=world["irina"]))
    with pytest.raises(Conflict, match="только что заняли"):
        uow.commit()


# --- Часть 1. Модерация через сервис и BR-11 ---


def test_moderate_publish(uow, make_event):
    event = make_event(status="pending", starts_at=in_days(3, 18), ends_at=in_days(3, 20))
    result = EventService(uow, now=lambda: event.starts_at - timedelta(minutes=1)).moderate(
        event.id, "published"
    )
    assert result.status == "published"


def test_moderate_reject(uow, make_event):
    event = make_event(status="pending", starts_at=in_days(3, 18), ends_at=in_days(3, 20))
    result = EventService(uow).moderate(event.id, "rejected")
    assert result.status == "rejected"


def test_moderate_repeat_publish_is_conflict(uow, make_event):
    event = make_event(status="pending", starts_at=in_days(3, 18), ends_at=in_days(3, 20))
    service = EventService(uow, now=lambda: event.starts_at - timedelta(hours=1))
    service.moderate(event.id, "published")
    with pytest.raises(Conflict, match="на модерации"):
        service.moderate(event.id, "published")


def test_moderate_not_found(uow):
    with pytest.raises(NotFound):
        EventService(uow).moderate(999_999, "published")


@pytest.mark.parametrize("delta_minutes", [0, 1])
def test_moderate_br11_cannot_publish_started(uow, make_event, delta_minutes):
    event = make_event(status="pending", starts_at=in_days(3, 18), ends_at=in_days(3, 20))
    fake_now = event.starts_at + timedelta(minutes=delta_minutes)
    with pytest.raises(Conflict, match="уже началось"):
        EventService(uow, now=lambda: fake_now).moderate(event.id, "published")
    assert event.status == "pending"


# --- Часть 2. Часы как зависимость (границы BR-4 и BR-5) ---


def test_register_br4_before_start_ok(uow, world, make_event):
    event = make_event(starts_at=in_days(3, 18), ends_at=in_days(3, 20))
    service = RegistrationService(uow, now=lambda: event.starts_at - timedelta(minutes=1))
    reg = service.register(world["anna"], event.id)
    assert reg.status == "active"


@pytest.mark.parametrize("delta_minutes", [0, 1])
def test_register_br4_at_or_after_start_conflict(uow, world, make_event, delta_minutes):
    event = make_event(starts_at=in_days(3, 18), ends_at=in_days(3, 20))
    fake_now = event.starts_at + timedelta(minutes=delta_minutes)
    with pytest.raises(Conflict, match="уже началось"):
        RegistrationService(uow, now=lambda: fake_now).register(world["anna"], event.id)


def test_cancel_br5_before_start_ok(uow, world, make_event):
    event = make_event(starts_at=in_days(3, 18), ends_at=in_days(3, 20))
    RegistrationService(uow, now=lambda: event.starts_at - timedelta(hours=2)).register(
        world["anna"], event.id
    )
    RegistrationService(uow, now=lambda: event.starts_at - timedelta(minutes=1)).cancel(
        world["anna"], event.id
    )
    assert not uow.registrations.is_registered(event.id, world["anna"].id)


@pytest.mark.parametrize("delta_minutes", [0, 1])
def test_cancel_br5_at_or_after_start_conflict(uow, world, make_event, delta_minutes):
    event = make_event(starts_at=in_days(3, 18), ends_at=in_days(3, 20))
    RegistrationService(uow, now=lambda: event.starts_at - timedelta(hours=2)).register(
        world["anna"], event.id
    )
    fake_now = event.starts_at + timedelta(minutes=delta_minutes)
    with pytest.raises(Conflict, match="уже началось"):
        RegistrationService(uow, now=lambda: fake_now).cancel(world["anna"], event.id)


# --- Часть 3. Подделка репозитория (без базы данных) ---


def _fake_uow(*events: FakeEvent) -> FakeUnitOfWork:
    return FakeUnitOfWork(
        clubs=[FakeClub(id=1, name="IT", slug="it")],
        rooms=[FakeRoom(id=1, name="Малая", building="А", capacity=2)],
        events=list(events),
    )


def _fake_fields(**changes) -> dict:
    return {
        "club_id": 1,
        "room_id": 1,
        "title": "Семинар",
        "description": "",
        "starts_at": in_days(2, 18),
        "ends_at": in_days(2, 20),
        "capacity": 2,
    } | changes


def test_fake_room_capacity_br6():
    service = EventService(_fake_uow())
    with pytest.raises(Conflict, match="вмещает 2 человек"):
        service.check_rules(_fake_fields(capacity=3))


def test_fake_room_overlap_br1():
    existing = FakeEvent(
        id=10,
        club_id=1,
        room_id=1,
        title="Занято",
        starts_at=in_days(2, 19),
        ends_at=in_days(2, 21),
        capacity=2,
        status="published",
    )
    service = EventService(_fake_uow(existing))
    with pytest.raises(Conflict, match="занята: Занято"):
        service.check_rules(_fake_fields())


def test_fake_adjacent_and_self_no_overlap_br1():
    existing = FakeEvent(
        id=10,
        club_id=1,
        room_id=1,
        title="Соседнее",
        starts_at=in_days(2, 16),
        ends_at=in_days(2, 18),
        capacity=2,
        status="published",
    )
    service = EventService(_fake_uow(existing))
    service.check_rules(_fake_fields())
    service.check_rules(_fake_fields(starts_at=in_days(2, 16), ends_at=in_days(2, 18)), event_id=10)


# --- Часть 4. Перенос регистрации пользователя в AuthService ---


def test_auth_service_register_and_duplicate_conflict(uow):
    service = AuthService(uow)
    user = service.register(
        email="fresh.student@tsu.ru",
        full_name="Новый Студент",
        password="very-strong-password-123",
    )
    assert user.id is not None
    assert user.role == "student"

    with pytest.raises(Conflict, match="уже зарегистрирован"):
        service.register(
            email="FRESH.STUDENT@tsu.ru",
            full_name="Дубликат",
            password="another-strong-password-456",
        )