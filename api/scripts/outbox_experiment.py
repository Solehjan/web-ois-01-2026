import threading
import time
from collections import Counter
from datetime import datetime, timezone

from sqlalchemy import delete, select

from app.db import SessionLocal
from app.models import OutboxMessage
from app.outbox import BATCH, MAX_ATTEMPTS, deliver_once

TOTAL = 100
KIND = "experiment_skip_locked"


class CountingNotifier:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.counts: Counter[int] = Counter()

    def send(self, message_id: int, recipient: str, subject: str, body: str) -> None:
        time.sleep(0.005)
        with self.lock:
            self.counts[message_id] += 1


def seed_messages() -> list[int]:
    with SessionLocal() as session:
        session.execute(delete(OutboxMessage).where(OutboxMessage.kind == KIND))
        msgs = [
            OutboxMessage(
                kind=KIND,
                recipient=f"exp{i}@test.local",
                subject="Эксперимент",
                body=f"Сообщение #{i}",
            )
            for i in range(TOTAL)
        ]
        session.add_all(msgs)
        session.commit()
        return [m.id for m in msgs]


def run_mode(label: str, *, use_for_update: bool, skip_locked: bool) -> None:
    ids = seed_messages()
    notifier = CountingNotifier()
    barrier = threading.Barrier(2)
    per_worker = [0, 0]
    empty_batches = [0, 0]

    def worker(idx: int) -> None:
        barrier.wait()
        while True:
            if use_for_update:
                delivered = deliver_once(notifier, skip_locked=skip_locked)
            else:
                with SessionLocal() as session:
                    rows = list(
                        session.scalars(
                            select(OutboxMessage)
                            .where(
                                OutboxMessage.kind == KIND,
                                OutboxMessage.sent_at.is_(None),
                                OutboxMessage.attempts < MAX_ATTEMPTS,
                            )
                            .order_by(OutboxMessage.id)
                            .limit(BATCH)
                        )
                    )
                    delivered = 0
                    for m in rows:
                        m.attempts += 1
                        notifier.send(m.id, m.recipient, m.subject, m.body)
                        m.sent_at = datetime.now(timezone.utc)
                        delivered += 1
                    session.commit()
            per_worker[idx] += delivered
            if delivered == 0:
                empty_batches[idx] += 1
                with SessionLocal() as s:
                    left = s.scalar(
                        select(OutboxMessage.id)
                        .where(OutboxMessage.kind == KIND, OutboxMessage.sent_at.is_(None))
                        .limit(1)
                    )
                    if left is None:
                        break

    started = time.perf_counter()
    threads = [threading.Thread(target=worker, args=(i,)) for i in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.perf_counter() - started

    delivered_counts = [notifier.counts[mid] for mid in ids]
    duplicates = sum(1 for c in delivered_counts if c > 1)
    missed = sum(1 for c in delivered_counts if c == 0)
    print(f"=== {label} ===")
    print(f"Всего отправок: {sum(delivered_counts)} из {TOTAL} сообщений")
    print(f"По потокам: worker1={per_worker[0]}, worker2={per_worker[1]} (пустых пачек: {empty_batches})")
    print(f"min={min(delivered_counts)}, max={max(delivered_counts)}, дублей={duplicates}, пропущено={missed}")
    print(f"Время: {elapsed:.3f} с\n")

    with SessionLocal() as session:
        session.execute(delete(OutboxMessage).where(OutboxMessage.kind == KIND))
        session.commit()


if __name__ == "__main__":
    run_mode("1) FOR UPDATE SKIP LOCKED (skip_locked=True)", use_for_update=True, skip_locked=True)
    run_mode("2) FOR UPDATE без SKIP LOCKED (skip_locked=False)", use_for_update=True, skip_locked=False)
    run_mode("3) Обычный SELECT без FOR UPDATE", use_for_update=False, skip_locked=False)