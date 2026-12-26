from fastapi.testclient import TestClient
from main import app

client = TestClient(app)


def login(username, password):
    return client.post("/api/auth/login",
                       json={"username": username, "password": password})


def test_login_then_dashboard():
    r = login("demo", "demo12345")
    assert r.status_code == 200
    token = r.json()["access_token"]
    d = client.get("/api/dashboard",
                   headers={"Authorization": f"Bearer {token}"})
    assert d.status_code == 200
    activity = client.get("/api/me/activity",
                          headers={"Authorization": f"Bearer {token}"})
    assert activity.status_code == 200
    assert activity.json()["retention_days"] == 90
    assert activity.json()["events"][0]["event_type"] == "account.login_succeeded"


def test_wrong_password_gives_no_token():
    r = login("demo", "wrong-password")
    assert r.status_code in (400, 401)
    assert "access_token" not in r.json()


def test_checkin_then_insights():
    token = login("demo", "demo12345").json()["access_token"]
    h = {"Authorization": f"Bearer {token}"}
    body = {"sleep_duration": 7, "study_hours": 4, "screen_time": 5,
            "caffeine_intake": 1, "sleep_quality": 7}
    c = client.post("/api/checkin", json=body, headers=h)
    assert c.status_code == 200
    assert c.json()["aura_message"] is None
    assert c.json()["dashboard"]["companion_message"] is None
    i = client.get("/api/insights", headers=h)
    assert i.status_code == 200
    activity = client.get("/api/me/activity", headers=h).json()["events"]
    assert any(event["event_type"] == "checkin.saved" for event in activity)