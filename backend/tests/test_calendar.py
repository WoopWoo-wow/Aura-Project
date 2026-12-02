from datetime import date

from fastapi.testclient import TestClient

import main


class FakeConnection:
    def __init__(self):
        self.params = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, _query, params):
        self.params = params
        return self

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
