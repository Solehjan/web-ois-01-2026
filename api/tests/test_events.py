import pytest

from tests.conftest import in_days

def new_event(world, **fields) -> dict:
    body = {
        "title": "Новая лекция", "club_id": world["it"].id, "room_id": world["small"].id,
        "starts_at": in_days(2, 18).isoformat(), "ends_at": in_days(2, 20).isoformat(), "capacity": 2,
    }

    return body | fields

def test_organizer_creates_pending_event(client_for, world):
    response = client_for(world["irina"]).post("/api/events", json=new_event(world))
    assert response.status_code == 201
    assert response.json()["status"] == "pending"
    assert response.json()["free_seats"] == 2

@pytest.mark.parametrize(
    ("start", "end", "code"),
    [
        (18, 20, 409),
        (19, 21, 409),
        (17, 19, 409),
        (20, 22, 201),
        (16, 18, 201),
    ],
)
def test_room_overlap(client_for, world, make_event, start, end, code):
    make_event(title="Занято", starts_at=in_days(2, 18), ends_at=in_days(2, 20))
    body = new_event(world, starts_at=in_days(2, start).isoformat(), ends_at=in_days(2, end).isoformat())
    response = client_for(world["irina"]).post("/api/events", json=body)
    assert response.status_code == code
    if code == 409:
        assert "Занято" in response.json()["detail"]

def test_cancelled_event_does_not_hold_room(client_for, world, make_event):
    make_event(status="cancelled", starts_at=in_days(2, 18), ends_at=in_days(2, 20))
    assert client_for(world["irina"]).post("/api/events", json=new_event(world)).status_code == 201

def test_capacity_not_above_room(client_for, world):
    response = client_for(world["irina"]).post("/api/events", json=new_event(world, capacity=3))
    assert response.status_code == 409
    assert "вмещает 2" in response.json()["detail"]

def test_end_after_start(client_for, world):
    body = new_event(world, starts_at=in_days(2, 20).isoformat(), ends_at=in_days(2, 18).isoformat())
    assert client_for(world["irina"]).post("/api/events", json=body).status_code == 422

def test_afisha_shows_only_published(client_for, make_event):
    make_event(title="Опубликовано")
    make_event(title="На модерации", status="pending", starts_at=in_days(3, 18), ends_at=in_days(3, 20))
    titles = [item["title"] for item in client_for().get("/api/events").json()["items"]]
    assert titles == ["Опубликовано"]

@pytest.mark.parametrize(("who", "code"), [(None, 404), ("anna", 404), ("gleb", 404), ("irina", 200), ("admin", 200)])
def test_unpublished_visible_only_to_own(client_for, world, make_event, who, code):
    event = make_event(status="pending")
    client = client_for(world[who] if who else None)
    assert client.get(f"/api/events/{event.id}").status_code == code




def test_patch_shifts_within_own_time(client_for, world, make_event):
    event = make_event(starts_at=in_days(2, 18), ends_at=in_days(2, 20))
    response = client_for(world["irina"]).patch(
        f"/api/events/{event.id}",
        json={"starts_at": in_days(2, 19).isoformat(), "ends_at": in_days(2, 21).isoformat()},
    )
    assert response.status_code == 200
    assert response.json()["starts_at"].startswith(in_days(2, 19).strftime("%Y-%m-%dT19:00"))


def test_patch_checks_room_overlap_br1(client_for, world, make_event):
    first = make_event(title="Первое", starts_at=in_days(2, 14), ends_at=in_days(2, 16))
    make_event(title="Второе", starts_at=in_days(2, 18), ends_at=in_days(2, 20))
    response = client_for(world["irina"]).patch(
        f"/api/events/{first.id}",
        json={"starts_at": in_days(2, 19).isoformat(), "ends_at": in_days(2, 21).isoformat()},
    )
    assert response.status_code == 409
    assert "Второе" in response.json()["detail"]


def test_patch_checks_capacity_br6(client_for, world, make_event):
    event = make_event(capacity=2)
    response = client_for(world["irina"]).patch(
        f"/api/events/{event.id}",
        json={"capacity": 3},
    )
    assert response.status_code == 409
    assert "вмещает 2" in response.json()["detail"]


def test_patch_checks_time_order_br7(client_for, world, make_event):
    event = make_event(starts_at=in_days(2, 18), ends_at=in_days(2, 20))
    response = client_for(world["irina"]).patch(
        f"/api/events/{event.id}",
        json={"ends_at": in_days(2, 17).isoformat()},
    )
    assert response.status_code == 422


@pytest.mark.parametrize(
    ("who", "code"),
    [(None, 401), ("anna", 403), ("gleb", 403), ("irina", 200), ("admin", 200)],
)
def test_patch_permissions_br8(client_for, world, make_event, who, code):
    event = make_event()
    client = client_for(world[who] if who else None)
    response = client.patch(f"/api/events/{event.id}", json={"title": "Обновлённое название"})
    assert response.status_code == code


@pytest.mark.parametrize(
    ("who", "code"),
    [(None, 401), ("anna", 403), ("gleb", 403), ("irina", 204), ("admin", 204)],
)
def test_delete_permissions_br8(client_for, world, make_event, who, code):
    event = make_event()
    client = client_for(world[who] if who else None)
    assert client.delete(f"/api/events/{event.id}").status_code == code


def test_delete_event_cascades_registrations(client_for, session, world, make_event, make_registration):
    from sqlalchemy import select
    from app.models import Registration

    event = make_event()
    make_registration(event, world["anna"])
    make_registration(event, world["boris"])

    response = client_for(world["irina"]).delete(f"/api/events/{event.id}")
    assert response.status_code == 204
    left = session.scalars(select(Registration).where(Registration.event_id == event.id)).all()
    assert left == []