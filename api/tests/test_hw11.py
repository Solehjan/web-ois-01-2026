from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.domain_events import EventCancelled, SeatsChanged
from app.models import OutboxMessage, Registration
from app.outbox import MAX_ATTEMPTS, cleanup_old_sent
from app.services.events import EventService
from app.services.registrations import RegistrationService
from app.uow import UnitOfWork
from tests.conftest import in_days


def outbox(session, *, kind: str | None = None) -> list[OutboxMessage]:
    query = select(OutboxMessage).order_by(OutboxMessage.id)
    if kind is not None:
        query = query.where(OutboxMessage.kind == kind)
    return list(session.scalars(query))


# --- Часть 1. Отмена мероприятия организатором ---


@pytest.mark.parametrize(
    ("who", "code"),
    [(None, 401), ("anna", 403), ("gleb", 403), ("irina", 200), ("admin", 200)],
)
def test_cancel_event_permissions(client_for, world, make_event, who, code):
    event = make_event(status="published")
    client = client_for(world[who] if who else None)
    response = client.post(f"/api/events/{event.id}/cancel")
    assert response.status_code == code
    if code == 200:
        assert response.json()["status"] == "cancelled"


def test_cancel_pending_event_allowed(client_for, world, make_event):
    event = make_event(status="pending")
    response = client_for(world["irina"]).post(f"/api/events/{event.id}/cancel")
    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"


def test_cancel_notifies_only_active_participants_and_dispatches_events(session, world, make_event):
    event = make_event(capacity=3)
    session.add_all([
        Registration(event_id=event.id, user_id=world["anna"].id, status="active"),
        Registration(event_id=event.id, user_id=world["boris"].id, status="cancelled"),
    ])
    session.flush()

    uow = UnitOfWork(session)
    EventService(uow).cancel(world["irina"], event.id)

    assert EventCancelled(event.id) in uow.dispatched
    assert SeatsChanged(event.id) in uow.dispatched
    messages = outbox(session, kind="event_cancelled")
    assert [m.recipient for m in messages] == ["anna@test.local"]
    assert "отменено" in messages[0].subject.lower()


def test_cancel_repeat_and_started_conflict(client_for, world, make_event):
    event = make_event(status="published")
    irina = client_for(world["irina"])
    assert irina.post(f"/api/events/{event.id}/cancel").status_code == 200
    assert irina.post(f"/api/events/{event.id}/cancel").status_code == 409

    started = make_event(starts_at=in_days(0, 0), ends_at=in_days(2, 0), status="published")
    assert irina.post(f"/api/events/{started.id}/cancel").status_code == 409


def test_cancel_frees_room_for_new_event(client_for, world, make_event):
    start, end = in_days(4, 18), in_days(4, 20)
    event = make_event(starts_at=start, ends_at=end, status="published")
    irina = client_for(world["irina"])

    assert irina.post(f"/api/events/{event.id}/cancel").status_code == 200

    response = irina.post(
        "/api/events",
        json={
            "title": "Замена лекции",
            "club_id": world["it"].id,
            "room_id": world["small"].id,
            "starts_at": start.isoformat(),
            "ends_at": end.isoformat(),
            "capacity": 2,
        },
    )
    assert response.status_code == 201


# --- Часть 3. Реакция «Мест не осталось» без правки RegistrationService ---


def test_sold_out_notifies_own_club_organizers_once(session, world, make_event):
    event = make_event(title="Git без боли", capacity=2, club=world["it"])
    uow = UnitOfWork(session)
    reg_service = RegistrationService(uow)

    # Первое место из двух — письма ещё нет
    reg_service.register(world["anna"], event.id)
    assert outbox(session, kind="event_sold_out") == []

    # Последнее место занято — письмо только организатору IT-клуба (Ирине, не Глебу)
    reg_service.register(world["boris"], event.id)
    messages = outbox(session, kind="event_sold_out")
    assert len(messages) == 1
    assert messages[0].recipient == "irina@test.local"
    assert messages[0].subject == "Мест не осталось: Git без боли"

    # Освободили место и снова заняли — второго письма нет
    reg_service.cancel(world["boris"], event.id)
    reg_service.register(world["vera"], event.id)
    assert len(outbox(session, kind="event_sold_out")) == 1


# --- Часть 4. Уборка старых сообщений и статистика очереди ---


def test_cleanup_deletes_only_old_sent_messages(session):
    now = datetime.now(timezone.utc)
    old_sent = OutboxMessage(
        kind="test", recipient="a@test.local", subject="s", body="b",
        created_at=now - timedelta(days=40), sent_at=now - timedelta(days=31), attempts=1,
    )
    recent_sent = OutboxMessage(
        kind="test", recipient="b@test.local", subject="s", body="b",
        created_at=now - timedelta(days=15), sent_at=now - timedelta(days=10), attempts=1,
    )
    old_unsent = OutboxMessage(
        kind="test", recipient="c@test.local", subject="s", body="b",
        created_at=now - timedelta(days=60), sent_at=None, attempts=MAX_ATTEMPTS,
    )
    session.add_all([old_sent, recent_sent, old_unsent])
    session.commit()

    deleted = cleanup_old_sent(session, now=now)
    assert deleted == 1
    remaining = {m.recipient for m in outbox(session)}
    assert remaining == {"b@test.local", "c@test.local"}


@pytest.mark.parametrize(("who", "code"), [(None, 401), ("anna", 403), ("irina", 403), ("admin", 200)])
def test_outbox_stats_permissions(client_for, world, who, code):
    client = client_for(world[who] if who else None)
    assert client.get("/api/admin/outbox-stats").status_code == code


def test_outbox_stats_counts_and_oldest_age(client_for, session, world):
    now = datetime.now(timezone.utc)
    session.add_all([
        OutboxMessage(
            kind="test", recipient="p1@test.local", subject="s", body="b",
            created_at=now - timedelta(seconds=120), attempts=0, sent_at=None,
        ),
        OutboxMessage(
            kind="test", recipient="p2@test.local", subject="s", body="b",
            created_at=now - timedelta(seconds=30), attempts=2, sent_at=None,
        ),
        OutboxMessage(
            kind="test", recipient="e1@test.local", subject="s", body="b",
            created_at=now - timedelta(seconds=600), attempts=MAX_ATTEMPTS, sent_at=None,
        ),
        OutboxMessage(
            kind="test", recipient="done@test.local", subject="s", body="b",
            created_at=now - timedelta(days=5), attempts=1, sent_at=now - timedelta(days=4),
        ),
    ])
    session.flush()

    response = client_for(world["admin"]).get("/api/admin/outbox-stats")
    assert response.status_code == 200
    data = response.json()
    assert data["pending"] == 2
    assert data["exhausted"] == 1
    assert 595 <= data["oldest_undelivered_age_seconds"] <= 630