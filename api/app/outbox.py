import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.notifier import Notifier
from app.repositories import OutboxRepository

logger = logging.getLogger("app.outbox")

BATCH = 20
MAX_ATTEMPTS = 5
INTERVAL = 2.0
RETENTION = timedelta(days=30)
CLEANUP_INTERVAL = 3600.0


def deliver_pending(session: Session, notifier: Notifier, *, skip_locked: bool = True) -> int:
    delivered = 0
    for message in OutboxRepository(session).take_pending(
        BATCH, MAX_ATTEMPTS, skip_locked=skip_locked
    ):
        message.attempts += 1
        try:
            notifier.send(message.id, message.recipient, message.subject, message.body)
        except Exception as exc:
            message.last_error = f"{type(exc).__name__}: {exc}"[:500]
            logger.warning(
                "Не доставлено сообщение %s (попытка %s): %s",
                message.id,
                message.attempts,
                exc,
                extra={"action": "notify_failed", "message_id": message.id},
            )
        else:
            message.sent_at = datetime.now(timezone.utc)
            delivered += 1
    session.commit()
    return delivered


def deliver_once(notifier: Notifier, *, skip_locked: bool = True) -> int:
    with SessionLocal() as session:
        return deliver_pending(session, notifier, skip_locked=skip_locked)


def cleanup_old_sent(session: Session, *, now: datetime | None = None) -> int:
    cutoff = (now or datetime.now(timezone.utc)) - RETENTION
    deleted = OutboxRepository(session).delete_old_sent(cutoff)
    session.commit()
    if deleted:
        logger.info("Удалено старых доставленных сообщений из outbox: %s", deleted)
    return deleted


def cleanup_once() -> int:
    with SessionLocal() as session:
        return cleanup_old_sent(session)


async def run_outbox(notifier: Notifier) -> None:
    last_cleanup = 0.0
    while True:
        try:
            await asyncio.to_thread(deliver_once, notifier)
            now_mono = time.monotonic()
            if now_mono - last_cleanup >= CLEANUP_INTERVAL:
                await asyncio.to_thread(cleanup_once)
                last_cleanup = now_mono
        except Exception:
            logger.exception("Сбой цикла доставки, повтор через %s с", INTERVAL)
        await asyncio.sleep(INTERVAL)
        