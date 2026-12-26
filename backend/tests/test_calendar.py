from datetime import date, timedelta

from fastapi.testclient import TestClient

import main


class FakeConnection:
    def __init__(self):
        self.params = None
        self.activity = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, query, params):
        if query.startswith("insert into user_activity_events"):
            self.activity = params
        elif query.lstrip().startswith("select log_date"):
            self.params = params
        return self

    def commit(self):
        pass

    def fetchall(self):
        return [{
            "log_date": date(2026, 12, 2),
            "hours_slept": 6.5,
            "sleep_quality": 5,
            "study_hours": 7.0,
            "screen_time": 4.0,
            "caffeine_cups": 2,
            "temperature_c": 31.0,
            "risk_level": 1,
            "calculated_sleep_debt": 3.5,
        }]


def test_calendar_returns_only_the_requested_month_for_the_logged_in_user(monkeypatch):
    connection = FakeConnection()
    monkeypatch.setattr(main, "db", lambda: connection)
    main.app.dependency_overrides[main.get_current_user] = lambda: "user-1"
    try:
        response = TestClient(main.app).get("/api/calendar?year=2026&month=12")
    finally:
        main.app.dependency_overrides.pop(main.get_current_user, None)

    assert response.status_code == 200
    assert connection.params == ("user-1", date(2026, 12, 1), date(2027, 1, 1))
    assert response.json() == {
        "year": 2026,
        "month": 12,
        "days": [{
            "log_date": "2026-12-02",
            "hours_slept": 6.5,
            "sleep_quality": 5,
            "study_hours": 7.0,
            "screen_time": 4.0,
            "caffeine_cups": 2,
            "temperature_c": 31.0,
            "risk_level": 1,
            "risk_label": "Moderate",
            "calculated_sleep_debt": 3.5,
        }],
    }


def test_calendar_rejects_invalid_month():
    main.app.dependency_overrides[main.get_current_user] = lambda: "user-1"
    try:
        response = TestClient(main.app).get("/api/calendar?year=2026&month=13")
    finally:
        main.app.dependency_overrides.pop(main.get_current_user, None)
    assert response.status_code == 422


def test_history_export_contains_only_the_authenticated_user_data(monkeypatch):
    connection = FakeConnection()
    monkeypatch.setattr(main, "db", lambda: connection)
    main.app.dependency_overrides[main.get_current_user] = lambda: "user-1"
    try:
        response = TestClient(main.app).get("/api/history/export")
    finally:
        main.app.dependency_overrides.pop(main.get_current_user, None)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["content-disposition"].endswith('filename="aura-checkins.csv"')
    assert connection.params == ("user-1",)
    assert "2026-12-02,6.5,5,7.0,4.0,2,31.0,1,3.5" in response.text
    assert connection.activity == ("user-1", "account.history_exported")


def test_history_trends_return_only_the_requested_date_range(monkeypatch):
    connection = FakeConnection()
    monkeypatch.setattr(main, "db", lambda: connection)
    main.app.dependency_overrides[main.get_current_user] = lambda: "user-1"
    try:
        response = TestClient(main.app).get(
            "/api/history/trends?from_date=2026-12-01&to_date=2026-12-31"
        )
    finally:
        main.app.dependency_overrides.pop(main.get_current_user, None)

    assert response.status_code == 200
    assert connection.params == ("user-1", date(2026, 12, 1), date(2026, 12, 31))
    assert response.json()["days"][0] == {
        "log_date": "2026-12-02",
        "hours_slept": 6.5,
        "sleep_quality": 5,
        "study_hours": 7.0,
        "screen_time": 4.0,
        "caffeine_cups": 2,
        "risk_level": 1,
        "risk_label": "Moderate",
    }


def test_history_trends_reject_reversed_dates():
    main.app.dependency_overrides[main.get_current_user] = lambda: "user-1"
    try:
        response = TestClient(main.app).get(
            "/api/history/trends?from_date=2026-12-31&to_date=2026-12-01"
        )
    finally:
        main.app.dependency_overrides.pop(main.get_current_user, None)
    assert response.status_code == 422


def test_edit_checkin_preserves_the_original_weather(monkeypatch):
    log_date = date.today() - timedelta(days=1)
    queries = []

    class Result:
        def fetchone(self):
            return {"temperature_c": 24.5}

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def execute(self, query, params):
            queries.append((query.lower(), params))
            return Result()

        def commit(self):
            pass

    model_temperatures = []
    monkeypatch.setattr(main, "db", lambda: Connection())
    monkeypatch.setattr(main, "run_model", lambda _inputs, temp: (model_temperatures.append(temp) or 1, {}))
    monkeypatch.setattr(main, "recompute_sleep_history", lambda *_: None)
    monkeypatch.setattr(main, "build_dashboard", lambda _user_id: {"history": []})
    main.app.dependency_overrides[main.get_current_user] = lambda: "user-1"
    try:
        response = TestClient(main.app).patch(
            f"/api/checkin/{log_date.isoformat()}",
            json={
                "sleep_duration": 7,
                "study_hours": 5,
                "screen_time": 4,
                "caffeine_intake": 1,
                "sleep_quality": 7,
            },
        )
    finally:
        main.app.dependency_overrides.pop(main.get_current_user, None)

    assert response.status_code == 200
    assert model_temperatures == [24.5]
    update_query, update_params = queries[1]
    assert "temperature_c" not in update_query
    assert update_params == (7.0, 1, 7, 5.0, 4.0, 1, "user-1", log_date)
