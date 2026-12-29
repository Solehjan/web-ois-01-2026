"""Гонка за аудиторию (BR-1): три одновременных POST /api/events в одну аудиторию на одно время."""
import json
import os
import random
import threading
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

BASE_URL = os.environ.get("API_URL", "http://localhost:8000")
TOMSK = timezone(timedelta(hours=7))


def main() -> None:
    # Каждый запуск берёт случайный будущий слот, чтобы можно было прогонять скрипт подряд без сброса БД
    day_offset = random.randint(40, 300)
    hour = random.randint(10, 19)
    start = datetime.now(TOMSK).replace(hour=hour, minute=0, second=0, microsecond=0) + timedelta(days=day_offset)
    end = start + timedelta(hours=2)

    barrier = threading.Barrier(3)

    def send_request(idx: int) -> tuple[int, int, str]:
        payload = json.dumps({
            "title": f"Гонка за аудиторию #{idx}",
            "description": "Проверка BR-1 при конкурентных запросах",
            "club_id": 1,
            "room_id": 3,
            "starts_at": start.isoformat(),
            "ends_at": end.isoformat(),
            "capacity": 10,
        }).encode("utf-8")

        req = urllib.request.Request(
            f"{BASE_URL}/api/events",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        barrier.wait()  # стартуем все 3 запроса в один момент
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return idx, resp.status, resp.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            return idx, exc.code, exc.read().decode("utf-8")

    print(f"Слот: {start:%Y-%m-%d %H:%M}–{end:%H:%M}, аудитория room_id=3")
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(send_request, [1, 2, 3]))

    created = sum(1 for _, code, _ in results if code == 201)
    for idx, code, body in results:
        try:
            parsed = json.loads(body)
            summary = f"id={parsed['id']}" if code == 201 else parsed.get("detail", body)
        except Exception:
            summary = body
        print(f"Поток {idx}: HTTP {code} -> {summary}")
    print(f"Итого создано мероприятий: {created} из 3")


if __name__ == "__main__":
    main()