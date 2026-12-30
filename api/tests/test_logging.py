import json
import logging

import pytest
from starlette.testclient import TestClient

from app.logs import setup_logging
from app.main import app
from app.settings import Settings, settings as current_settings
from tests.conftest import in_days


@pytest.mark.parametrize(
    ("scenario", "expected_reason"),
    [
        ("not_published", "not_published"),
        ("already_started", "already_started"),
        ("already_registered", "already_registered"),
        ("no_seats", "no_seats"),
    ],
)
def test_registration_rejection_logged_with_reason(
    client_for, world, make_event, make_registration, caplog, scenario, expected_reason
):
    if scenario == "not_published":
        event = make_event(status="pending")
    elif scenario == "already_started":
        event = make_event(starts_at=in_days(0, 0), ends_at=in_days(2, 0))
    elif scenario == "already_registered":
        event = make_event(capacity=2)
        make_registration(event, world["anna"])
    else:
        event = make_event(capacity=1)
        make_registration(event, world["boris"])

    anna = client_for(world["anna"])
    with caplog.at_level(logging.INFO, logger="app.registrations"):
        response = anna.post(f"/api/events/{event.id}/registrations")

    assert response.status_code == 409
    record = next(r for r in caplog.records if getattr(r, "action", None) == "register_rejected")
    assert record.reason == expected_reason
    assert record.event_id == event.id
    assert record.user_id == world["anna"].id


def test_failed_login_logged_as_warning_with_email(client_for, world, caplog):
    email = world["anna"].email
    with caplog.at_level(logging.WARNING, logger="app.auth"):
        response = client_for().post("/api/auth/login", json={"email": email.upper(), "password": "wrong"})

    assert response.status_code == 401
    record = next(r for r in caplog.records if getattr(r, "action", None) == "login_failed")
    assert record.levelno == logging.WARNING
    assert record.email == email


def test_unhandled_exception_logged_with_request_id_and_hidden_from_client(caplog):
    def boom():
        raise RuntimeError("secret-internal-crash-details")

    app.add_api_route("/_test_boom", boom, methods=["GET"])
    try:
        client = TestClient(app, base_url="https://testserver", raise_server_exceptions=False)
        with caplog.at_level(logging.ERROR, logger="app.access"):
            response = client.get("/_test_boom", headers={"X-Request-Id": "req-boom-42"})

        assert response.status_code == 500
        assert "secret-internal-crash-details" not in response.text
        assert "Traceback" not in response.text

        error_records = [r for r in caplog.records if r.levelno == logging.ERROR and r.name == "app.access"]
        assert error_records, "Ожидалась запись ERROR в app.access"
        rec = error_records[-1]
        assert rec.request_id == "req-boom-42"
        assert rec.exc_info is not None
        assert rec.exc_info[0] is RuntimeError
    finally:
        app.router.routes[:] = [r for r in app.router.routes if getattr(r, "path", None) != "/_test_boom"]


def test_json_log_format_emits_valid_json_lines(capsys):
    setup_logging(Settings(log_format="json", log_level="INFO"))
    try:
        client = TestClient(app, base_url="https://testserver")
        response = client.get("/api/health", headers={"X-Request-Id": "req-json-1"})
        assert response.status_code == 200
        out = capsys.readouterr().out.strip()
        lines = [line for line in out.splitlines() if line.strip()]
        assert lines, "Ожидалась хотя бы одна строка JSON-лога"
        for line in lines:
            parsed = json.loads(line)
            assert "level" in parsed
            assert "request_id" in parsed
            assert "message" in parsed
        assert any(json.loads(line)["request_id"] == "req-json-1" for line in lines)
    finally:
        setup_logging(current_settings)