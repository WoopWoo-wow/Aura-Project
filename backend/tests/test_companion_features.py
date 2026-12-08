from datetime import date, timedelta
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

import main
from main import app


def test_weekly_recap_shows_a_comparison_only_with_enough_logs():
    today = date.today()
    current = [
        {"log_date": today - timedelta(days=2), "hours_slept": 7.0},
        {"log_date": today - timedelta(days=1), "hours_slept": 8.0},
        {"log_date": today, "hours_slept": 9.0},
    ]
    previous = [
        {"log_date": today - timedelta(days=9), "hours_slept": 6.0},
        {"log_date": today - timedelta(days=8), "hours_slept": 7.0},
        {"log_date": today - timedelta(days=7), "hours_slept": 8.0},
    ]

    recap = main.build_weekly_recap(current, previous, 8.0)

    assert recap["status"] == "ready"
    assert recap["average_sleep_hours"] == 8.0
    assert recap["nights_at_target"] == 2
    assert recap["sleep_change_hours"] == 1.0
    assert "compared with the prior week" in recap["message"]


def test_weekly_recap_does_not_infer_patterns_from_one_checkin():
    recap = main.build_weekly_recap(
        [{"log_date": date.today(), "hours_slept": 6.5}],
        [{"log_date": date.today() - timedelta(days=7), "hours_slept": 9.0}],
        8.0,
    )

    assert recap["status"] == "building"
    assert recap["sleep_change_hours"] is None


def test_companion_action_validation_sets_tomorrow_and_requires_experiment_length():
    plan = main.CompanionActionCreate(
        title="  Put my phone away before bed  ",
        category="screen",
        action_type="plan",
    )
    assert plan.title == "Put my phone away before bed"
    assert plan.planned_for == date.today() + timedelta(days=1)

    with pytest.raises(ValidationError, match="3- or 7-day duration"):
        main.CompanionActionCreate(
            title="Try a different caffeine choice",
            category="caffeine",
            action_type="experiment",
        )


def test_experiment_rating_unlocks_after_duration():
    today = date.today()
    row = {
        "action_id": UUID("00000000-0000-0000-0000-000000000001"),
        "title": "A calmer phone routine",
        "category": "screen",
        "action_type": "experiment",
        "status": "active",
        "created_on": today - timedelta(days=3),
        "planned_for": None,
        "experiment_days": 3,
        "outcome": None,
        "completed_on": None,
    }

    payload = main.companion_action_payload(row, today)

    assert payload["can_rate"] is True
    assert payload["days_remaining"] == 0


def test_create_plan_is_saved_for_authenticated_user(monkeypatch):
    today = date.today()
    action_id = UUID("00000000-0000-0000-0000-000000000002")
    row = {
        "action_id": action_id,
        "title": "Pick one study priority",
        "category": "study",
        "action_type": "plan",
        "status": "active",
        "created_on": today,
        "planned_for": today + timedelta(days=1),
        "experiment_days": None,
        "outcome": None,
        "completed_on": None,
    }

    class Result:
        def fetchone(self):
            return row

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def execute(self, query, params):
            assert "insert into companion_actions" in query.lower()
            assert params[0] == "user-7"
            assert params[3] == "plan"
            return Result()

        def commit(self):
            pass

    monkeypatch.setattr(main, "db", lambda: Connection())
    monkeypatch.setitem(app.dependency_overrides, main.get_current_user, lambda: "user-7")
    response = TestClient(app).post(
        "/api/companion/actions",
        json={"title": "Pick one study priority", "category": "study", "action_type": "plan"},
    )

    assert response.status_code == 201
    assert response.json()["id"] == str(action_id)
    assert response.json()["planned_for"] == (today + timedelta(days=1)).isoformat()


def test_experiment_cannot_be_rated_before_its_trial_ends(monkeypatch):
    today = date.today()
    action_id = UUID("00000000-0000-0000-0000-000000000003")
    current = {
        "action_id": action_id,
        "title": "Try a gentler evening routine",
        "category": "sleep",
        "action_type": "experiment",
        "status": "active",
        "created_on": today - timedelta(days=1),
        "planned_for": None,
        "experiment_days": 3,
        "outcome": None,
        "completed_on": None,
    }

    class Result:
        def fetchone(self):
            return current

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def execute(self, query, params):
            assert "where action_id = %s and user_id = %s" in query.lower()
            assert params == (action_id, "user-7")
            return Result()

    monkeypatch.setattr(main, "db", lambda: Connection())
    monkeypatch.setitem(app.dependency_overrides, main.get_current_user, lambda: "user-7")
    response = TestClient(app).patch(
        f"/api/companion/actions/{action_id}",
        json={"outcome": "helped"},
    )

    assert response.status_code == 409
    assert "experiment period" in response.json()["detail"]
