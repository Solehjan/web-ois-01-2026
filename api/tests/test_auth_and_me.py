from tests.conftest import PASSWORD, in_days


def test_login_wrong_password_and_unknown_email_same_response(client_for, world):
    anon = client_for()
    wrong_pw = anon.post("/api/auth/login", json={"email": world["anna"].email, "password": "wrong-password-123"})
    unknown = anon.post("/api/auth/login", json={"email": "nobody@test.local", "password": PASSWORD})

    assert wrong_pw.status_code == 401
    assert unknown.status_code == 401
    assert wrong_pw.json() == unknown.json()


def test_logout_invalidates_session(client_for, world):
    anna = client_for(world["anna"])
    assert anna.get("/api/auth/me").status_code == 200
    assert anna.post("/api/auth/logout").status_code == 204
    assert anna.get("/api/auth/me").status_code == 401


def test_my_registrations_only_active_ordered_without_others(client_for, world, make_event, make_registration):
    late = make_event(title="Позднее", starts_at=in_days(5, 18), ends_at=in_days(5, 20))
    early = make_event(title="Раннее", starts_at=in_days(2, 18), ends_at=in_days(2, 20))
    cancelled_ev = make_event(title="Отменённая запись", starts_at=in_days(3, 18), ends_at=in_days(3, 20))
    foreign_ev = make_event(title="Чужая запись", starts_at=in_days(1, 18), ends_at=in_days(1, 20))

    make_registration(late, world["anna"], status="active")
    make_registration(early, world["anna"], status="active")
    make_registration(cancelled_ev, world["anna"], status="cancelled")
    make_registration(foreign_ev, world["boris"], status="active")

    response = client_for(world["anna"]).get("/api/me/registrations")
    assert response.status_code == 200
    titles = [row["title"] for row in response.json()]
    assert titles == ["Раннее", "Позднее"]