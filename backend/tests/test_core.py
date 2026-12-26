import logging
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

import main
from main import (
    CheckinIn,
    FailedLoginLimiter,
    FocusSessionIn,
    SleepIn,
    app,
    compute_bedtime,
    get_weather_temp,
    get_weather_temp_with_status,
    num,
    weather_result,
    HOT_NIGHT_C,
    HUMID_NIGHT_PCT,
)


def test_num_rounds_to_one_decimal():
    assert num(6.456) == 6.5
    assert num("7.04") == 7.0


def test_num_keeps_none():
    assert num(None) is None


def test_profile_update_trims_optional_text():
    profile = main.ProfileUpdateIn(
        display_name="  Alex  ",
        nickname="  Lex  ",
        location="  Cebu City ",
    )
    assert profile.display_name == "Alex"
    assert profile.nickname == "Lex"
    assert profile.location == "Cebu City"

    with pytest.raises(ValidationError):
        main.ProfilePictureIn(image="data:image/svg+xml;base64,PHN2Zz4=")
    with pytest.raises(ValidationError):
        main.ProfilePictureIn(image="data:image/png;base64,not-base64")
    with pytest.raises(ValidationError):
        main.ProfilePictureIn(image="data:image/png;base64,YXZhdGFy")


def test_profile_picture_upload_saves_secure_url_and_replaces_old_asset(monkeypatch):
    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, query, _params):
            if query.startswith("select profile_picture_public_id"):
                return FakeResult({"profile_picture_public_id": "old-asset"})
            return FakeResult(None)

        def commit(self):
            pass

    class FakeResult:
        def __init__(self, row):
            self.row = row

        def fetchone(self):
            return self.row

    destroyed = []
    monkeypatch.setattr(main, "configure_cloudinary", lambda: None)
    monkeypatch.setattr(main, "db", FakeConnection)
    monkeypatch.setattr(
        main.cloudinary.uploader,
        "upload",
        lambda *_args, **_kwargs: {
            "secure_url": "https://res.cloudinary.com/demo/image/upload/new.png",
            "public_id": "new-asset",
        },
    )
    monkeypatch.setattr(
        main.cloudinary.uploader,
        "destroy",
        lambda public_id, **_kwargs: destroyed.append(public_id) or {"result": "ok"},
    )
    main.app.dependency_overrides[main.get_current_user] = lambda: "user-id"
    try:
        response = TestClient(main.app).put(
            "/api/me/profile-picture",
            json={
                "image": (
                    "data:image/png;base64,"
                    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/lWQAAAAASUVORK5CYII="
                )
            },
        )
    finally:
        main.app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json() == {
        "profile_picture": "https://res.cloudinary.com/demo/image/upload/new.png"
    }
    assert destroyed == ["old-asset"]


def test_bedtime_no_debt_no_heat():
    r = compute_bedtime("07:00", 8.0, 0, None, None)
    assert r["bedtime"] == "23:00"
    assert r["debt_adjustment_min"] == 0
    assert r["hot_humid_night"] is False


def test_bedtime_debt_adds_up_to_one_hour():
    r = compute_bedtime("07:00", 8.0, 20, None, None)
    assert r["debt_adjustment_min"] == 60
    assert r["bedtime"] == "22:00"


def test_bedtime_hot_humid_night_adds_30_min():
    r = compute_bedtime("07:00", 8.0, 0, HOT_NIGHT_C, HUMID_NIGHT_PCT)
    assert r["hot_humid_night"] is True
    assert r["heat_adjustment_min"] == 30
    assert r["bedtime"] == "22:30"


def test_weather_without_opted_in_location_is_not_live():
    assert get_weather_temp(None, None) == (30.0, False)


def test_weather_uses_the_supplied_coordinates(monkeypatch):
    from main import httpx

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"current": {"temperature_2m": 27.5}}

    def fake_get(url, *, params, timeout):
        assert params["latitude"] == 7.1
        assert params["longitude"] == 125.6
        return Response()

    monkeypatch.setattr(httpx, "get", fake_get)
    assert get_weather_temp(7.1, 125.6) == (27.5, True)


def test_weather_uses_last_real_reading_when_request_fails(monkeypatch):
    from main import httpx

    class GoodResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {"current": {"temperature_2m": 29.3}}

    monkeypatch.setattr(httpx, "get", lambda *args, **kwargs: GoodResponse())
    assert get_weather_temp(9.8, 126.1) == (29.3, True)

    class BadResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {}

    monkeypatch.setattr(httpx, "get", lambda *args, **kwargs: BadResponse())
    assert get_weather_temp(9.8, 126.1) == (29.3, False)
    assert get_weather_temp_with_status(9.8, 126.1) == (29.3, False, True)
    assert weather_result(29.3, False, True) == {
        "temperature_c": 29.3,
        "weather_live": False,
        "weather_cached": True,
    }


def test_weather_fallback_is_not_reported_as_a_real_reading():
    assert weather_result(30.0, False, False) == {
        "temperature_c": None,
        "weather_live": False,
        "weather_cached": False,
    }


def test_health_endpoint_returns_a_request_id():
    response = TestClient(app).get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["x-request-id"]


def test_request_log_excludes_query_string(caplog):
    with caplog.at_level(logging.INFO, logger="aura"):
        response = TestClient(app).get("/health?token=must-not-be-logged")
    assert response.status_code == 200
    assert "request_complete" in caplog.text
    assert "must-not-be-logged" not in caplog.text


def test_readiness_checks_database_and_returns_generic_failure(monkeypatch):
    class HealthyConnection:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return False

        def execute(self, query):
            assert query == "select 1"

    monkeypatch.setattr(main, "db", HealthyConnection)
    assert TestClient(app).get("/health/ready").json() == {"status": "ready"}

    def unavailable_db():
        raise main.psycopg.OperationalError("private connection detail")

    monkeypatch.setattr(main, "db", unavailable_db)
    response = TestClient(app).get("/health/ready")
    assert response.status_code == 503
    assert response.json() == {"detail": "Required service is unavailable."}

    monkeypatch.setattr(main, "db", lambda: (_ for _ in ()).throw(main.PoolTimeout("pool full")))
    response = TestClient(app).get("/health/ready")
    assert response.status_code == 503


@pytest.mark.parametrize(
    "model, values",
    [
        (SleepIn, {"hours_slept": 7}),
        (CheckinIn, {
            "sleep_duration": 7,
            "study_hours": 4,
            "screen_time": 5,
            "caffeine_intake": 1,
            "sleep_quality": 7,
        }),
    ],
)
def test_checkin_models_reject_future_log_dates(model, values):
    with pytest.raises(ValidationError, match="log_date cannot be in the future"):
        model(**values, log_date=date.today() + timedelta(days=1))


def test_checkin_models_accept_today_and_past_log_dates():
    for model, values in (
        (SleepIn, {"hours_slept": 7}),
        (CheckinIn, {
            "sleep_duration": 7,
            "study_hours": 4,
            "screen_time": 5,
            "caffeine_intake": 1,
            "sleep_quality": 7,
        }),
    ):
        model(**values, log_date=date.today())
        model(**values, log_date=date.today() - timedelta(days=1))


def test_focus_session_requires_a_timezone_and_accepts_a_valid_session():
    with pytest.raises(ValidationError, match="started_at must include a timezone"):
        FocusSessionIn(
            log_date=date.today(),
            started_at=datetime.now(),
            duration_seconds=1500,
        )

    session = FocusSessionIn(
        log_date=date.today(),
        started_at=datetime.now(timezone.utc),
        duration_seconds=1500,
        label="  Study  ",
    )
    assert session.label == "Study"


def test_focus_session_rejects_future_dates_and_blank_labels():
    with pytest.raises(ValidationError, match="log_date cannot be in the future"):
        FocusSessionIn(
            log_date=date.today() + timedelta(days=1),
            started_at=datetime.now(timezone.utc),
            duration_seconds=1500,
        )
    with pytest.raises(ValidationError, match="label cannot be blank"):
        FocusSessionIn(
            log_date=date.today(),
            started_at=datetime.now(timezone.utc),
            duration_seconds=1500,
            label="  ",
        )


def test_health_endpoint_is_live():
    response = TestClient(app).get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_login_rate_limit_blocks_after_failure_threshold(monkeypatch):
    class EmptyResult:
        def fetchone(self):
            return None

    class EmptyConnection:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def execute(self, *_):
            return EmptyResult()

    monkeypatch.setattr(main, "db", lambda: EmptyConnection())
    monkeypatch.setattr(main, "login_attempt_limiter", FailedLoginLimiter(2, 60))
    client = TestClient(app)
    body = {"username": "missing-user", "password": "not-the-password"}

    assert [client.post("/api/auth/login", json=body).status_code for _ in range(2)] == [401, 401]
    limited = client.post("/api/auth/login", json=body)
    assert limited.status_code == 429
    assert int(limited.headers["Retry-After"]) > 0


def test_database_connections_have_a_bounded_timeout(monkeypatch):
    captured = {}

    class FakePool:
        def __init__(self, conninfo, **options):
            captured["conninfo"] = conninfo
            captured.update(options)

        def connection(self):
            class ConnectionContext:
                def __enter__(self):
                    return "pooled connection"

                def __exit__(self, *_args):
                    return False

            return ConnectionContext()

        def close(self):
            pass

    monkeypatch.setattr(main, "ConnectionPool", FakePool)
    monkeypatch.setattr(main, "_database_pool", None)

    with main.db() as conn:
        assert conn == "pooled connection"

    assert 0 < captured["kwargs"]["connect_timeout"] <= 15
    assert captured["min_size"] == main.DB_POOL_MIN_SIZE
    assert captured["max_size"] == main.DB_POOL_MAX_SIZE
    assert captured["max_size"] >= captured["min_size"]
    assert captured["timeout"] == main.DB_POOL_TIMEOUT_SECONDS


def test_login_reports_database_connection_failure(monkeypatch):
    def unavailable_db():
        raise main.psycopg.OperationalError("connection timed out")

    monkeypatch.setattr(main, "db", unavailable_db)
    monkeypatch.setattr(main, "login_attempt_limiter", FailedLoginLimiter())

    response = TestClient(app).post(
        "/api/auth/login",
        json={"username": "demo1", "password": "not-used"},
    )

    assert response.status_code == 503
    assert response.json()["detail"] == (
        "Login is temporarily unavailable because the database cannot be reached."
    )


def test_update_me_saves_sleep_settings(monkeypatch):
    class Result:
        def __init__(self, row=None):
            self.row = row or {
                "username": "student",
                "display_name": "Student",
                "target_sleep_hours": 7.5,
                "worst_habit": "caffeine",
                "daily_study_limit_hours": 5.0,
                "reminders_enabled": True,
                "reminder_time": "21:30:00",
                "affection_points": 0,
                "current_mood_state": "neutral",
            }

        def fetchone(self):
            return self.row

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def execute(self, query, params):
            if query.lower().startswith("select target_sleep_hours"):
                return Result({
                    "target_sleep_hours": 8.0,
                    "worst_habit": "all-nighters",
                    "daily_study_limit_hours": 6.0,
                    "reminders_enabled": False,
                    "reminder_time": datetime.strptime("20:00", "%H:%M").time(),
                })
            if query.startswith("insert into user_activity_events"):
                assert params == ("user-1", "account.preferences_updated")
                return Result()
            assert "update users" in query.lower()
            assert params == (7.5, "caffeine", 5.0, True, datetime.strptime("21:30", "%H:%M").time(), "user-1")
            return Result()

        def commit(self):
            pass

    monkeypatch.setattr(main, "db", lambda: Connection())
    monkeypatch.setitem(app.dependency_overrides, main.get_current_user, lambda: "user-1")

    response = TestClient(app).patch(
        "/api/me",
        json={
            "target_sleep_hours": 7.5,
            "worst_habit": "caffeine",
            "daily_study_limit_hours": 5.0,
            "reminders_enabled": True,
            "reminder_time": "21:30",
        },
    )

    assert response.status_code == 200
    assert response.json()["target_sleep_hours"] == 7.5
    assert response.json()["worst_habit"] == "caffeine"
    assert response.json()["daily_study_limit_hours"] == 5.0
    assert response.json()["reminders_enabled"] is True


def test_saving_unchanged_preferences_does_not_create_activity(monkeypatch):
    class Result:
        def fetchone(self):
            return {
                "target_sleep_hours": 8.0,
                "worst_habit": "all-nighters",
                "daily_study_limit_hours": 6.0,
                "reminders_enabled": False,
                "reminder_time": datetime.strptime("20:00", "%H:%M").time(),
                "username": "student",
                "display_name": "Student",
                "affection_points": 0,
                "current_mood_state": "neutral",
            }

    statements = []

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def execute(self, query, _params):
            statements.append(query.lower())
            return Result()

        def commit(self):
            pass

    monkeypatch.setattr(main, "db", lambda: Connection())
    monkeypatch.setitem(app.dependency_overrides, main.get_current_user, lambda: "user-1")
    response = TestClient(app).patch(
        "/api/me",
        json={
            "target_sleep_hours": 8,
            "worst_habit": "all-nighters",
        },
    )

    assert response.status_code == 200
    assert not any("insert into user_activity_events" in query for query in statements)


def test_delete_me_removes_warehouse_facts_before_deleting_user(monkeypatch):
    password_hash = main.hash_password("correct-password")

    class Result:
        def __init__(self, row):
            self.row = row

        def fetchone(self):
            return self.row

    class Connection:
        def __init__(self):
            self.queries = []

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def execute(self, query, params=()):
            self.queries.append(query.lower())
            if "select password_hash" in query.lower():
                return Result({"password_hash": password_hash, "profile_picture_public_id": None})
            if "to_regclass" in query.lower():
                return Result({"present": True})
            return Result(None)

        def commit(self):
            pass

    connection = Connection()
    monkeypatch.setattr(main, "db", lambda: connection)
    monkeypatch.setitem(app.dependency_overrides, main.get_current_user, lambda: "user-1")

    response = TestClient(app).request(
        "DELETE",
        "/api/me",
        json={"password": "correct-password", "confirmation": "DELETE"},
    )

    assert response.status_code == 200
    assert response.json() == {"status": "deleted"}
    fact_delete = next(i for i, query in enumerate(connection.queries) if "delete from fact_daily_checkin" in query)
    user_delete = next(i for i, query in enumerate(connection.queries) if "delete from users" in query)
    assert fact_delete < user_delete


def test_profile_update_saves_fields_for_authenticated_user(monkeypatch):
    profile = {
        "username": "student",
        "display_name": "Alex",
        "nickname": "Lex",
        "profile_picture": None,
        "location": "Cebu City",
    }

    class Result:
        def fetchone(self):
            return profile

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def execute(self, query, params):
            if query.startswith("insert into user_activity_events"):
                assert params == ("user-1", "account.profile_updated")
                return Result()
            assert "set display_name = %s, nickname = %s" in query
            assert params == ("Alex", "Lex", "Cebu City", "user-1")
            return Result()

        def commit(self):
            pass

    monkeypatch.setattr(main, "db", lambda: Connection())
    monkeypatch.setitem(app.dependency_overrides, main.get_current_user, lambda: "user-1")
    response = TestClient(app).patch(
        "/api/me/profile",
        json={
            "display_name": "Alex",
            "nickname": "Lex",
            "location": "Cebu City",
        },
    )

    assert response.status_code == 200
    assert response.json()["nickname"] == "Lex"


def test_history_reset_removes_user_history_and_resets_dashboard_totals(monkeypatch):
    password_hash = main.hash_password("correct-password")

    class Result:
        def __init__(self, row):
            self.row = row

        def fetchone(self):
            return self.row

    class Connection:
        def __init__(self):
            self.queries = []
            self.committed = False

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def execute(self, query, params=()):
            query = query.lower()
            self.queries.append(query)
            if "select password_hash" in query:
                return Result({"password_hash": password_hash})
            if "to_regclass" in query:
                return Result({"present": True})
            if query.startswith("insert into user_activity_events"):
                return Result(None)
            return Result(None)

        def commit(self):
            self.committed = True

    connection = Connection()
    monkeypatch.setattr(main, "db", lambda: connection)
    monkeypatch.setitem(app.dependency_overrides, main.get_current_user, lambda: "user-1")
    response = TestClient(app).post(
        "/api/history/reset",
        json={"password": "correct-password", "confirmation": "RESET HISTORY"},
    )

    assert response.status_code == 200
    assert response.json() == {"status": "reset"}
    assert any("delete from fact_daily_checkin" in query for query in connection.queries)
    assert any("delete from sleep_logs" in query for query in connection.queries)
    assert any("delete from focus_sessions" in query for query in connection.queries)
    assert any("set affection_points = 0, current_mood_state = 'neutral'" in query for query in connection.queries)
    assert any("delete from user_activity_events" in query for query in connection.queries)
    assert any("insert into user_activity_events" in query for query in connection.queries)
    assert connection.committed