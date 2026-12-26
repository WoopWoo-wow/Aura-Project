from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

import main


def test_activity_history_is_limited_to_authenticated_user_and_metadata(monkeypatch):
    occurred_at = datetime(2026, 12, 1, 12, 30, tzinfo=timezone.utc)
    queries = []

    class Result:
        def fetchall(self):
            return [{"event_type": "checkin.saved", "occurred_at": occurred_at}]

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, query, params=()):
            queries.append((query.lower(), params))
            return Result()

        def commit(self):
            pass

    monkeypatch.setattr(main, "db", Connection)
    monkeypatch.setitem(main.app.dependency_overrides, main.get_current_user, lambda: "user-123")
    try:
        response = TestClient(main.app).get("/api/me/activity?limit=25")
    finally:
        main.app.dependency_overrides.pop(main.get_current_user, None)

    assert response.status_code == 200
    assert response.json() == {
        "retention_days": 90,
        "events": [{
            "event_type": "checkin.saved",
            "occurred_at": "2026-12-01T12:30:00+00:00",
        }],
    }
    assert len(queries) == 1
    select_query, params = next(query for query in queries if "select event_type" in query[0])
    assert "where user_id = %s" in select_query
    assert params == ("user-123", 90, 25)
    assert set(response.json()["events"][0]) == {"event_type", "occurred_at"}


def test_activity_history_rejects_unbounded_limits(monkeypatch):
    monkeypatch.setitem(main.app.dependency_overrides, main.get_current_user, lambda: "user-123")
    response = TestClient(main.app).get("/api/me/activity?limit=1000")

    assert response.status_code == 422


@pytest.mark.parametrize(
    "error",
    [
        main.psycopg.OperationalError("private connection detail"),
        main.PoolTimeout("private pool detail"),
    ],
)
def test_activity_endpoint_reports_database_saturation_as_unavailable(monkeypatch, error):
    monkeypatch.setitem(main.app.dependency_overrides, main.get_current_user, lambda: "user-123")

    def exhausted_pool():
        raise error

    monkeypatch.setattr(main, "db", exhausted_pool)
    response = TestClient(main.app).get("/api/me/activity")

    assert response.status_code == 503
    assert response.json() == {
        "detail": "The database is temporarily unavailable. Please try again."
    }
