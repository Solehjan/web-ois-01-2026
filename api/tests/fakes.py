from dataclasses import dataclass
from datetime import datetime


@dataclass
class FakeClub:
    id: int
    name: str
    slug: str = ""


@dataclass
class FakeRoom:
    id: int
    name: str
    building: str
    capacity: int


@dataclass
class FakeEvent:
    id: int
    club_id: int
    room_id: int
    title: str
    starts_at: datetime
    ends_at: datetime
    capacity: int
    status: str = "published"


class FakeCatalogRepository:
    def __init__(self, clubs: list[FakeClub], rooms: list[FakeRoom]) -> None:
        self._clubs = list(clubs)
        self._rooms = list(rooms)

    def club(self, club_id: int) -> FakeClub | None:
        return next((c for c in self._clubs if c.id == club_id), None)

    def room(self, room_id: int) -> FakeRoom | None:
        return next((r for r in self._rooms if r.id == room_id), None)


class FakeEventRepository:
    ACTIVE = ("pending", "published")

    def __init__(self, events: list[FakeEvent] | None = None) -> None:
        self._events = list(events or [])

    def find_overlapping(
        self,
        room_id: int,
        starts_at: datetime,
        ends_at: datetime,
        exclude_id: int | None = None,
    ) -> FakeEvent | None:
        for ev in self._events:
            if ev.room_id != room_id:
                continue
            if ev.status not in self.ACTIVE:
                continue
            if exclude_id is not None and ev.id == exclude_id:
                continue
            if ev.starts_at < ends_at and ev.ends_at > starts_at:
                return ev
        return None


class FakeUnitOfWork:
    def __init__(
        self,
        clubs: list[FakeClub],
        rooms: list[FakeRoom],
        events: list[FakeEvent] | None = None,
    ) -> None:
        self.catalog = FakeCatalogRepository(clubs, rooms)
        self.events = FakeEventRepository(events)
        