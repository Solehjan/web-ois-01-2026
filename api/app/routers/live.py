import asyncio
from collections.abc import AsyncIterable

from fastapi import APIRouter, Request
from fastapi.sse import EventSourceResponse, ServerSentEvent
from starlette.concurrency import run_in_threadpool

from app.db import SessionLocal
from app.live import hub, seats_snapshot, viewers_hub

router = APIRouter(prefix="/api/live", tags=["Реальное время"])


def load_snapshot() -> list[dict]:
    with SessionLocal() as session:
        return seats_snapshot(session)


@router.get("/seats", response_class=EventSourceResponse, summary="Поток свободных мест")
async def seats_stream() -> AsyncIterable[ServerSentEvent]:
    subscription = hub.subscribe()
    try:
        snapshot = await run_in_threadpool(load_snapshot)
        yield ServerSentEvent(event="snapshot", data=snapshot, retry=3000)
        while not (subscription.dropped and subscription.queue.empty()):
            payload = await subscription.queue.get()
            yield ServerSentEvent(event="seats", raw_data=payload)
    finally:
        hub.unsubscribe(subscription)


@router.get(
    "/events/{event_id}/viewers",
    response_class=EventSourceResponse,
    summary="Поток зрителей мероприятия",
)
async def viewers_stream(event_id: int, request: Request) -> AsyncIterable[ServerSentEvent]:
    subscription = viewers_hub.subscribe(event_id)
    try:
        first = True
        while not (subscription.dropped and subscription.queue.empty()):
            if await request.is_disconnected():
                break
            try:
                payload = await asyncio.wait_for(subscription.queue.get(), timeout=2.0)
                if first:
                    yield ServerSentEvent(event="viewers", raw_data=payload, retry=3000)
                    first = False
                else:
                    yield ServerSentEvent(event="viewers", raw_data=payload)
            except TimeoutError:
                if await request.is_disconnected():
                    break
                yield ServerSentEvent(comment="ping")
    finally:
        viewers_hub.unsubscribe(event_id, subscription)