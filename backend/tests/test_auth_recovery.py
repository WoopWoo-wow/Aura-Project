import pytest
from fastapi.testclient import TestClient

import main


class Cursor:
    def __init__(self, row=None):
        self.row = row

    def fetchone(self):
        return self.row


class AuthStore:
    def __init__(self):
        self.user = None
        self.codes = []
        self.activities = []
        self.commits = 0


class Connection:
    def __init__(self, store):
        self.store = store

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def execute(self, query, params=()):
        normalized = " ".join(query.lower().split())
        if normalized.startswith("select 1 from users"):
            username, email = params
            exists = self.store.user and (
                self.store.user["username"].lower() == username
                or self.store.user["email"].lower() == email
            )
            return Cursor({"exists": 1} if exists else None)
        if normalized.startswith("insert into users"):
            username, email = params[:2]
            self.store.user = {
                "user_id": "test-user",
                "username": username,
                "email": email,
                "password_hash": params[2],
                "email_verified": False,
                "email_verification_skipped": params[6],
            }
            return Cursor({"user_id": "test-user"})
        if normalized.startswith(
            "select user_id, password_hash, email, email_verified, email_verification_skipped "
            "from users"
        ):
            username = params[0]
            if self.store.user and self.store.user["username"].lower() == username:
                return Cursor(self.store.user)
            return Cursor()
        if normalized.startswith("select user_id, email_verified from users"):
            email = params[0]
            if self.store.user and self.store.user["email"].lower() == email:
                return Cursor({
                    "user_id": self.store.user["user_id"],
                    "email_verified": self.store.user["email_verified"],
                })
            return Cursor()
        if normalized.startswith("update email_codes"):
            user_id = params[0]
            for code in self.store.codes:
                if code["user_id"] == user_id:
                    code["used"] = True
            return Cursor()
        if normalized.startswith("insert into email_codes"):
            user_id, code_hash = params
            self.store.codes.append({"user_id": user_id, "hash": code_hash, "used": False})
            return Cursor()
        if normalized.startswith("insert into user_activity_events"):
            self.store.activities.append(params)
            return Cursor()
        raise AssertionError("Unexpected SQL in auth recovery test: " + normalized)

    def commit(self):
        self.store.commits += 1


def test_registration_can_recover_when_verification_email_delivery_fails(monkeypatch):
    store = AuthStore()
    monkeypatch.setattr(main, "db", lambda: Connection(store))
    monkeypatch.setattr(main, "hash_password", lambda value: "hashed:" + value)
    codes = iter(("123456", "654321"))
    monkeypatch.setattr(main, "make_code", lambda: next(codes))
    monkeypatch.setattr(main, "verification_request_limiter", main.VerificationRequestLimiter())
    sent = []
    attempts = []

    def send_code(email, code):
        if not attempts:
            attempts.append((email, code))
            raise RuntimeError("SMTP unavailable")
        sent.append((email, code))

    monkeypatch.setattr(main, "send_code", send_code)
    client = TestClient(main.app)
    registration = client.post(
        "/api/auth/register",
        json={
            "username": "fresh-user",
            "email": "fresh@example.org",
            "password": "secure-password",
            "display_name": "Fresh User",
        },
    )

    assert registration.status_code == 503
    assert "resend option" in registration.json()["detail"]
    assert store.user["email_verified"] is False
    assert len(store.codes) == 1
    assert store.activities == [("test-user", "account.registered")]

    resent = client.post(
        "/api/auth/resend-verification",
        json={"email": "fresh@example.org"},
    )

    assert resent.status_code == 200
    assert sent == [("fresh@example.org", "654321")]
    assert store.codes[0]["used"] is True
    assert store.codes[1]["used"] is False
    assert store.activities[-1] == ("test-user", "account.verification_resent")


def test_registration_can_skip_email_verification_and_login(monkeypatch):
    store = AuthStore()
    monkeypatch.setattr(main, "db", lambda: Connection(store))
    monkeypatch.setattr(main, "hash_password", lambda value: "hashed:" + value)
    monkeypatch.setattr(
        main, "verify_password", lambda password, hashed: hashed == "hashed:" + password
    )
    monkeypatch.setattr(main, "send_code", lambda *_: pytest.fail("No code should be sent"))
    monkeypatch.setattr(main, "login_attempt_limiter", main.FailedLoginLimiter())
    client = TestClient(main.app)

    registration = client.post(
        "/api/auth/register",
        json={
            "username": "skip-verify",
            "email": "skip@example.org",
            "password": "secure-password",
            "display_name": "Skip Verify",
            "verify_email": False,
        },
    )

    assert registration.status_code == 200
    assert registration.json() == {
        "status": "verification_skipped",
        "email": "skip@example.org",
    }
    assert store.user["email_verified"] is False
    assert store.user["email_verification_skipped"] is True
    assert store.codes == []

    login = client.post(
        "/api/auth/login",
        json={"username": "skip-verify", "password": "secure-password"},
    )
    assert login.status_code == 200
    assert login.json()["token_type"] == "bearer"
    assert store.activities == [
        ("test-user", "account.registered"),
        ("test-user", "account.login_succeeded"),
    ]


def test_login_still_requires_verification_when_not_skipped(monkeypatch):
    store = AuthStore()
    store.user = {
        "user_id": "pending-user",
        "username": "pending",
        "email": "pending@example.org",
        "password_hash": "hashed:secure-password",
        "email_verified": False,
        "email_verification_skipped": False,
    }
    monkeypatch.setattr(main, "db", lambda: Connection(store))
    monkeypatch.setattr(
        main, "verify_password", lambda password, hashed: hashed == "hashed:" + password
    )
    monkeypatch.setattr(main, "login_attempt_limiter", main.FailedLoginLimiter())

    response = TestClient(main.app).post(
        "/api/auth/login",
        json={"username": "pending", "password": "secure-password"},
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "Please verify your email first."
    assert store.activities == [("pending-user", "account.login_blocked")]


@pytest.mark.parametrize(
    "user",
    [
        None,
        {"user_id": "verified-user", "username": "verified", "email": "verified@example.org",
         "email_verified": True},
    ],
)
def test_resend_is_generic_and_sends_only_for_pending_accounts(monkeypatch, user):
    store = AuthStore()
    store.user = user
    monkeypatch.setattr(main, "db", lambda: Connection(store))
    monkeypatch.setattr(main, "verification_request_limiter", main.VerificationRequestLimiter())
    monkeypatch.setattr(main, "send_code", lambda *_: pytest.fail("No code should be sent"))
    client = TestClient(main.app)

    response = client.post(
        "/api/auth/resend-verification",
        json={"email": "verified@example.org"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "message": "If an unverified account matches that email, a new code will be sent."
    }


def test_resend_verification_is_rate_limited_per_client(monkeypatch):
    store = AuthStore()
    monkeypatch.setattr(main, "db", lambda: Connection(store))
    monkeypatch.setattr(
        main, "verification_request_limiter", main.VerificationRequestLimiter(max_requests=1)
    )
    client = TestClient(main.app)

    first = client.post("/api/auth/resend-verification", json={"email": "none@example.org"})
    second = client.post("/api/auth/resend-verification", json={"email": "none@example.org"})

    assert first.status_code == 200
    assert second.status_code == 429
