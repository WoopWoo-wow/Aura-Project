import atexit
import asyncio
import base64
import binascii
import csv
import io
import logging
import math
import os
import smtplib
import threading
import time
from contextlib import asynccontextmanager, contextmanager
from collections import OrderedDict, deque
from datetime import date, datetime, time as datetime_time, timedelta, timezone
from pathlib import Path
from typing import Literal, Optional
from uuid import UUID, uuid4

import bcrypt
import cloudinary
import cloudinary.exceptions
import cloudinary.uploader
import httpx
import joblib
import jwt
import pandas as pd
import psycopg
from psycopg_pool import ConnectionPool, PoolTimeout
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from psycopg.rows import dict_row
from pydantic import BaseModel, Field, field_validator, model_validator
from email_verify import make_code, send_code

load_dotenv()
DATABASE_URL = os.environ["DATABASE_URL"]
JWT_SECRET = os.environ["JWT_SECRET"]
JWT_HOURS = 24
LOGIN_MAX_FAILURES = 10
LOGIN_WINDOW_SECONDS = 15 * 60
DB_POOL_MIN_SIZE = int(os.getenv("DB_POOL_MIN_SIZE", "1"))
DB_POOL_MAX_SIZE = int(os.getenv("DB_POOL_MAX_SIZE", "10"))
DB_POOL_TIMEOUT_SECONDS = float(os.getenv("DB_POOL_TIMEOUT_SECONDS", "10"))

if DB_POOL_MIN_SIZE < 1 or DB_POOL_MAX_SIZE < DB_POOL_MIN_SIZE or DB_POOL_TIMEOUT_SECONDS <= 0:
    raise ValueError("Database pool sizes and timeout must be positive, with max size >= min size.")

_database_pool = None
_database_pool_lock = threading.Lock()


@asynccontextmanager
async def lifespan(_app):
    retention_task = asyncio.create_task(activity_retention_worker())
    try:
        yield
    finally:
        retention_task.cancel()
        try:
            await retention_task
        except asyncio.CancelledError:
            pass
        close_database_pool()

app = FastAPI(title="AURA API", lifespan=lifespan)


@app.exception_handler(psycopg.OperationalError)
async def database_unavailable(_request: Request, _exc: psycopg.OperationalError):
    return JSONResponse(
        status_code=503,
        content={"detail": "The database is temporarily unavailable. Please try again."},
    )


@app.exception_handler(PoolTimeout)
async def database_pool_exhausted(_request: Request, _exc: PoolTimeout):
    return JSONResponse(
        status_code=503,
        content={"detail": "The database is temporarily unavailable. Please try again."},
    )


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # tighten to your frontend URL on deploy
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def log_request(request: Request, call_next):
    request_id = str(uuid4())
    started_at = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        logger.exception(
            "request_failed request_id=%s method=%s path=%s",
            request_id,
            request.method,
            request.url.path,
        )
        raise

    duration_ms = (time.perf_counter() - started_at) * 1000
    response.headers["X-Request-ID"] = request_id
    logger.info(
        "request_complete request_id=%s method=%s path=%s status_code=%s duration_ms=%.2f",
        request_id,
        request.method,
        request.url.path,
        response.status_code,
        duration_ms,
    )
    return response


# ---- ML model (loaded once when the server starts) ----
model = joblib.load(Path(__file__).parent / "burnout_model.pkl")
RISK_LABELS = {0: "Low", 1: "Moderate", 2: "High"}


@contextmanager
def db():
    global _database_pool
    if _database_pool is None:
        with _database_pool_lock:
            if _database_pool is None:
                _database_pool = ConnectionPool(
                    DATABASE_URL,
                    min_size=DB_POOL_MIN_SIZE,
                    max_size=DB_POOL_MAX_SIZE,
                    timeout=DB_POOL_TIMEOUT_SECONDS,
                    max_waiting=DB_POOL_MAX_SIZE * 2,
                    open=True,
                    kwargs={"row_factory": dict_row, "connect_timeout": 10},
                )
    try:
        with _database_pool.connection() as conn:
            yield conn
    except PoolTimeout as exc:
        raise psycopg.OperationalError("Database connection pool is exhausted.") from exc


def close_database_pool():
    global _database_pool
    with _database_pool_lock:
        if _database_pool is not None:
            _database_pool.close()
            _database_pool = None


atexit.register(close_database_pool)


logger = logging.getLogger("aura")
ACTIVITY_RETENTION_DAYS = 90


def record_activity(conn, user_id: str, event_type: str) -> None:
    conn.execute(
        "insert into user_activity_events (user_id, event_type) values (%s, %s)",
        (user_id, event_type),
    )


def purge_expired_activity() -> None:
    with db() as conn:
        conn.execute(
            """delete from user_activity_events
               where occurred_at < now() - (%s * interval '1 day')""",
            (ACTIVITY_RETENTION_DAYS,),
        )
        conn.commit()


async def activity_retention_worker() -> None:
    while True:
        try:
            await asyncio.to_thread(purge_expired_activity)
        except Exception:
            logger.exception("activity_retention_cleanup_failed")
        await asyncio.sleep(24 * 60 * 60)


class FailedLoginLimiter:
    """Limit failed login attempts by client IP, in this server process."""

    def __init__(self, max_failures: int = LOGIN_MAX_FAILURES,
                 window_seconds: int = LOGIN_WINDOW_SECONDS):
        self.max_failures = max_failures
        self.window_seconds = window_seconds
        self._failures: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _active_failures(self, client_ip: str, now: float) -> deque:
        attempts = self._failures.setdefault(client_ip, deque())
        while attempts and now - attempts[0] >= self.window_seconds:
            attempts.popleft()
        if not attempts:
            self._failures.pop(client_ip, None)
            return deque()
        return attempts

    def check(self, client_ip: str) -> None:
        now = time.monotonic()
        with self._lock:
            attempts = self._active_failures(client_ip, now)
            if len(attempts) >= self.max_failures:
                retry = max(1, math.ceil(self.window_seconds - (now - attempts[0])))
                raise HTTPException(
                    429,
                    "Too many failed login attempts. Try again later.",
                    headers={"Retry-After": str(retry)},
                )

    def record_failure(self, client_ip: str) -> None:
        now = time.monotonic()
        with self._lock:
            attempts = self._active_failures(client_ip, now)
            attempts.append(now)
            self._failures[client_ip] = attempts

    def clear(self, client_ip: str) -> None:
        with self._lock:
            self._failures.pop(client_ip, None)


class VerificationRequestLimiter:
    """Limit verification-email requests per client IP in this server process."""

    def __init__(self, max_requests: int = 5, window_seconds: int = 15 * 60):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._requests: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def check_and_record(self, client_ip: str) -> None:
        now = time.monotonic()
        with self._lock:
            requests = self._requests.setdefault(client_ip, deque())
            while requests and now - requests[0] >= self.window_seconds:
                requests.popleft()
            if len(requests) >= self.max_requests:
                retry = max(1, math.ceil(self.window_seconds - (now - requests[0])))
                raise HTTPException(
                    429,
                    "Too many verification requests. Try again later.",
                    headers={"Retry-After": str(retry)},
                )
            requests.append(now)


class CurrentWeatherCache:
    """Bounded cache of the last real current temperature for each exact location."""

    def __init__(self, max_entries: int = 128):
        self.max_entries = max_entries
        self._readings: OrderedDict[tuple[float, float], float] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, latitude: float, longitude: float) -> Optional[float]:
        key = (latitude, longitude)
        with self._lock:
            temperature = self._readings.get(key)
            if temperature is not None:
                self._readings.move_to_end(key)
            return temperature

    def put(self, latitude: float, longitude: float, temperature: float) -> None:
        key = (latitude, longitude)
        with self._lock:
            self._readings[key] = temperature
            self._readings.move_to_end(key)
            while len(self._readings) > self.max_entries:
                self._readings.popitem(last=False)


login_attempt_limiter = FailedLoginLimiter()
verification_request_limiter = VerificationRequestLimiter()
current_weather_cache = CurrentWeatherCache()


def server_error(e: Exception) -> HTTPException:
    """Log the real error on the server, give the user only a generic message."""
    logger.exception("Unhandled error: %s", e)
    if isinstance(e, (psycopg.OperationalError, PoolTimeout)):
        return HTTPException(503, "The database is temporarily unavailable. Please try again.")
    return HTTPException(500, "Something went wrong on the server. Please try again.")


# =====================  AUTH  =====================
bearer = HTTPBearer()


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), hashed.encode())
    except Exception:
        return False


def create_token(user_id: str) -> str:
    exp = datetime.now(timezone.utc) + timedelta(hours=JWT_HOURS)
    return jwt.encode({"sub": user_id, "exp": exp}, JWT_SECRET, algorithm="HS256")


def get_current_user(creds: HTTPAuthorizationCredentials = Depends(bearer)) -> str:
    """Reads the login token and returns the user_id. Used by every protected endpoint."""
    try:
        payload = jwt.decode(creds.credentials, JWT_SECRET, algorithms=["HS256"])
        return payload["sub"]
    except Exception:
        raise HTTPException(401, "Invalid or expired token. Please log in again.")


@app.get("/api/me/activity")
def user_activity(
    limit: int = Query(50, ge=1, le=100),
    user_id: str = Depends(get_current_user),
):
    with db() as conn:
        rows = conn.execute(
            """select event_type, occurred_at from user_activity_events
               where user_id = %s and occurred_at >= now() - (%s * interval '1 day')
               order by occurred_at desc limit %s""",
            (user_id, ACTIVITY_RETENTION_DAYS, limit),
        ).fetchall()
    return {
        "retention_days": ACTIVITY_RETENTION_DAYS,
        "events": [
            {"event_type": row["event_type"], "occurred_at": row["occurred_at"].isoformat()}
            for row in rows
        ],
    }


class RegisterIn(BaseModel):
    username: str = Field(min_length=3, max_length=30)
    email: str = Field(max_length=120, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=72)
    display_name: str = Field(min_length=1, max_length=40)
    verify_email: bool = True
    target_sleep_hours: float = Field(default=8.0, ge=4, le=12)
    worst_habit: str = Field(default="all-nighters", max_length=40)


class LoginIn(BaseModel):
    username: str
    password: str


class ResendVerificationIn(BaseModel):
    email: str = Field(max_length=120, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class UserSettingsIn(BaseModel):
    target_sleep_hours: float = Field(ge=4, le=12)
    worst_habit: Literal["all-nighters", "caffeine", "scrolling"]
    daily_study_limit_hours: Optional[float] = Field(default=None, ge=0.5, le=24)
    reminders_enabled: Optional[bool] = None
    reminder_time: Optional[datetime_time] = None


class ProfileUpdateIn(BaseModel):
    display_name: str = Field(min_length=1, max_length=40)
    nickname: Optional[str] = Field(default=None, max_length=30)
    location: Optional[str] = Field(default=None, max_length=80)

    @field_validator("display_name")
    @classmethod
    def trim_display_name(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("Name cannot be blank.")
        return value

    @field_validator("nickname", "location")
    @classmethod
    def trim_optional_profile_text(cls, value):
        if value is None:
            return None
        return value.strip() or None

class ProfilePictureIn(BaseModel):
    image: str = Field(max_length=550_000)

    @field_validator("image")
    @classmethod
    def validate_image(cls, value):
        prefix, separator, encoded = value.partition(",")
        allowed_types = {
            "data:image/png;base64": (b"\x89PNG\r\n\x1a\n",),
            "data:image/jpeg;base64": (b"\xff\xd8\xff",),
            "data:image/webp;base64": (b"RIFF",),
        }
        if separator != "," or prefix not in allowed_types:
            raise ValueError("Profile picture must be a PNG, JPEG, or WebP image.")
        try:
            image = base64.b64decode(encoded, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise ValueError("Profile picture must contain valid image data.") from exc
        if not image or len(image) > 400 * 1024:
            raise ValueError("Profile pictures must be 400 KB or smaller.")
        signature = allowed_types[prefix][0]
        if not image.startswith(signature) or (
            prefix == "data:image/webp;base64"
            and (len(image) < 12 or image[8:12] != b"WEBP")
        ):
            raise ValueError("Profile picture data does not match its image type.")
        return value


class DeleteAccountIn(BaseModel):
    password: str = Field(min_length=8, max_length=72)
    confirmation: Literal["DELETE"]


class ResetHistoryIn(BaseModel):
    password: str = Field(min_length=8, max_length=72)
    confirmation: Literal["RESET HISTORY"]


class CompanionActionCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    category: Literal["sleep", "screen", "caffeine", "study", "movement", "wellbeing", "other"]
    action_type: Literal["plan", "experiment"]
    planned_for: Optional[date] = None
    experiment_days: Optional[Literal[3, 7]] = None

    @field_validator("title")
    @classmethod
    def trim_action_title(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("Action title cannot be blank.")
        return value

    @model_validator(mode="after")
    def validate_action_type_fields(self):
        if self.action_type == "experiment":
            if self.experiment_days is None or self.planned_for is not None:
                raise ValueError("Experiments need a 3- or 7-day duration and cannot have a plan date.")
        else:
            if self.experiment_days is not None:
                raise ValueError("Plans cannot have an experiment duration.")
            tomorrow = date.today() + timedelta(days=1)
            if self.planned_for is not None and self.planned_for != tomorrow:
                raise ValueError("Plans can only be saved for tomorrow.")
            self.planned_for = tomorrow
        return self


class CompanionActionUpdate(BaseModel):
    status: Optional[Literal["done", "skipped"]] = None
    outcome: Optional[Literal["helped", "no_change", "harder"]] = None

    @model_validator(mode="after")
    def require_one_update(self):
        if (self.status is None) == (self.outcome is None):
            raise ValueError("Provide either a completion status or an experiment outcome.")
        return self


class FocusSessionIn(BaseModel):
    log_date: date
    started_at: datetime
    duration_seconds: int = Field(ge=60, le=14400)
    label: str = Field(default="Focus session", min_length=1, max_length=80)

    @field_validator("log_date")
    @classmethod
    def reject_future_focus_date(cls, value):
        if value > date.today():
            raise ValueError("log_date cannot be in the future")
        return value

    @field_validator("started_at")
    @classmethod
    def require_valid_start_time(cls, value):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("started_at must include a timezone")
        if value > datetime.now(timezone.utc) + timedelta(minutes=1):
            raise ValueError("started_at cannot be in the future")
        return value

    @field_validator("label")
    @classmethod
    def require_nonempty_label(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("label cannot be blank")
        return value


@app.post("/api/auth/register")
def register(body: RegisterIn):
    username = body.username.strip().lower()
    email = body.email.strip().lower()
    with db() as conn:
        taken = conn.execute(
            "select 1 from users where lower(username) = %s or lower(email) = %s",
            (username, email),
        ).fetchone()
        if taken:
            raise HTTPException(409, "That username or email is already taken.")
        user = conn.execute(
            """insert into users (username, email, password_hash, display_name,
                                  target_sleep_hours, worst_habit, email_verification_skipped)
               values (%s, %s, %s, %s, %s, %s, %s)
               returning user_id""",
            (username, email, hash_password(body.password), body.display_name.strip(),
             body.target_sleep_hours, body.worst_habit, not body.verify_email),
        ).fetchone()
        record_activity(conn, user["user_id"], "account.registered")
        if body.verify_email:
            code = issue_verification_code(conn, user["user_id"])
        conn.commit()
    if not body.verify_email:
        return {"status": "verification_skipped", "email": email}
    try:
        send_code(email, code)
    except (OSError, RuntimeError, smtplib.SMTPException) as exc:
        logger.warning("verification email delivery failed error_type=%s", type(exc).__name__)
        raise HTTPException(
            503,
            "Could not send the verification email. Use the resend option to try again.",
        ) from exc
    return {"status": "verify_email", "email": email}


def issue_verification_code(conn, user_id: str) -> str:
    conn.execute(
        "update email_codes set used = true where user_id = %s and used = false",
        (user_id,),
    )
    code = make_code()
    conn.execute(
        """insert into email_codes (user_id, code_hash, expires_at)
           values (%s, %s, now() + interval '10 minutes')""",
        (user_id, hash_password(code)),
    )
    return code


@app.post("/api/auth/resend-verification")
def resend_verification(body: ResendVerificationIn, request: Request):
    client_ip = request.client.host if request.client else "unknown"
    verification_request_limiter.check_and_record(client_ip)
    email = body.email.strip().lower()
    with db() as conn:
        user = conn.execute(
            "select user_id, email_verified from users where lower(email) = %s",
            (email,),
        ).fetchone()
        if not user or user["email_verified"]:
            return {
                "message": "If an unverified account matches that email, a new code will be sent."
            }
        code = issue_verification_code(conn, user["user_id"])
        record_activity(conn, user["user_id"], "account.verification_resent")
        conn.commit()
    try:
        send_code(email, code)
    except (OSError, RuntimeError, smtplib.SMTPException) as exc:
        logger.warning("verification email resend failed error_type=%s", type(exc).__name__)
        raise HTTPException(503, "Could not send the verification email. Please try again later.") from exc
    return {"message": "If an unverified account matches that email, a new code will be sent."}


class VerifyIn(BaseModel):
    email: str = Field(max_length=120)
    code: str = Field(min_length=6, max_length=6)


@app.post("/api/auth/verify")
def verify_email(body: VerifyIn):
    email = body.email.strip().lower()
    bad = HTTPException(400, "Invalid or expired code.")
    with db() as conn:
        user = conn.execute(
            "select user_id from users where lower(email) = %s", (email,)
        ).fetchone()
        if not user:
            raise bad
        row = conn.execute(
            """select code_id, code_hash, attempts from email_codes
               where user_id = %s and used = false and expires_at > now()
               order by created_at desc limit 1""",
            (user["user_id"],),
        ).fetchone()
        if not row or row["attempts"] >= 5:
            raise bad
        if not verify_password(body.code, row["code_hash"]):
            conn.execute(
                "update email_codes set attempts = attempts + 1 where code_id = %s",
                (row["code_id"],),
            )
            conn.commit()
            raise bad
        conn.execute("update email_codes set used = true where code_id = %s", (row["code_id"],))
        conn.execute(
            """update users set email_verified = true, email_verification_skipped = false
               where user_id = %s""",
            (user["user_id"],),
        )
        record_activity(conn, user["user_id"], "account.email_verified")
        conn.commit()
    return {"access_token": create_token(str(user["user_id"])), "token_type": "bearer"}

@app.post("/api/auth/login")
def login(body: LoginIn, request: Request):
    client_ip = request.client.host if request.client else "unknown"
    login_attempt_limiter.check(client_ip)
    username = body.username.strip().lower()
    try:
        with db() as conn:
            user = conn.execute(
                """select user_id, password_hash, email, email_verified,
                          email_verification_skipped
                   from users where lower(username) = %s""",
                (username,),
            ).fetchone()
            valid_password = bool(
                user
                and user["password_hash"]
                and verify_password(body.password, user["password_hash"])
            )
            if user:
                if not valid_password:
                    record_activity(conn, user["user_id"], "account.login_failed")
                elif user["email"] and not user["email_verified"] and not user["email_verification_skipped"]:
                    record_activity(conn, user["user_id"], "account.login_blocked")
                else:
                    record_activity(conn, user["user_id"], "account.login_succeeded")
                conn.commit()
    except (psycopg.OperationalError, PoolTimeout) as exc:
        logger.exception("Database unavailable during login")
        raise HTTPException(
            503, "Login is temporarily unavailable because the database cannot be reached."
        ) from exc
    # same message for wrong username or wrong password, so nobody can probe usernames
    if not valid_password:
        login_attempt_limiter.record_failure(client_ip)
        raise HTTPException(401, "Invalid username or password.")
    login_attempt_limiter.clear(client_ip)
    if user["email"] and not user["email_verified"] and not user["email_verification_skipped"]:
        raise HTTPException(403, "Please verify your email first.")
    return {"access_token": create_token(str(user["user_id"])), "token_type": "bearer"}


@app.get("/health", tags=["health"])
def health():
    """Liveness check; it intentionally does not expose database or secret status."""
    return {"status": "ok"}


@app.get("/health/ready", tags=["health"])
def readiness():
    """Readiness check for traffic routing; verifies the database without exposing details."""
    try:
        with db() as conn:
            conn.execute("select 1")
    except (psycopg.Error, PoolTimeout) as exc:
        logger.warning("readiness_check_failed dependency=database error_type=%s", type(exc).__name__)
        raise HTTPException(503, "Required service is unavailable.") from exc
    return {"status": "ready"}


def configure_cloudinary():
    cloud_name = os.getenv("CLOUDINARY_CLOUD_NAME")
    api_key = os.getenv("CLOUDINARY_API_KEY")
    api_secret = os.getenv("CLOUDINARY_API_SECRET")
    if not all((cloud_name, api_key, api_secret)):
        raise HTTPException(503, "Profile picture storage is not configured.")
    cloudinary.config(
        cloud_name=cloud_name,
        api_key=api_key,
        api_secret=api_secret,
        secure=True,
    )


def destroy_cloudinary_asset(public_id: str) -> None:
    try:
        configure_cloudinary()
        result = cloudinary.uploader.destroy(
            public_id,
            invalidate=True,
            resource_type="image",
        )
        if result.get("result") not in ("ok", "not found"):
            logger.warning(
                "cloudinary_asset_cleanup_incomplete public_id=%s result=%s",
                public_id,
                result.get("result"),
            )
    except (HTTPException, cloudinary.exceptions.Error):
        logger.exception("cloudinary_asset_cleanup_failed public_id=%s", public_id)


@app.get("/api/me")
def me(user_id: str = Depends(get_current_user)):
    with db() as conn:
        user = conn.execute(
            """select username, display_name, target_sleep_hours, worst_habit,
                      daily_study_limit_hours, reminders_enabled, reminder_time,
                      affection_points, current_mood_state, nickname, profile_picture, location
               from users where user_id = %s""",
            (user_id,),
        ).fetchone()
    if not user:
        raise HTTPException(404, "User not found.")
    return user


@app.patch("/api/me")
def update_me(body: UserSettingsIn, user_id: str = Depends(get_current_user)):
    with db() as conn:
        previous = conn.execute(
            """select target_sleep_hours, worst_habit, daily_study_limit_hours,
                      reminders_enabled, reminder_time
               from users where user_id = %s for update""",
            (user_id,),
        ).fetchone()
        if not previous:
            raise HTTPException(404, "User not found.")
        changed = (
            previous["target_sleep_hours"] != body.target_sleep_hours
            or previous["worst_habit"] != body.worst_habit
            or (
                body.daily_study_limit_hours is not None
                and previous["daily_study_limit_hours"] != body.daily_study_limit_hours
            )
            or (
                body.reminders_enabled is not None
                and previous["reminders_enabled"] != body.reminders_enabled
            )
            or (
                body.reminder_time is not None
                and previous["reminder_time"] != body.reminder_time
            )
        )
        user = conn.execute(
            """update users
               set target_sleep_hours = %s, worst_habit = %s,
                   daily_study_limit_hours = coalesce(%s, daily_study_limit_hours),
                   reminders_enabled = coalesce(%s, reminders_enabled),
                   reminder_time = coalesce(%s, reminder_time)
               where user_id = %s
               returning username, display_name, target_sleep_hours, worst_habit,
                         daily_study_limit_hours, reminders_enabled, reminder_time,
                         affection_points, current_mood_state, nickname, profile_picture, location""",
            (body.target_sleep_hours, body.worst_habit, body.daily_study_limit_hours,
             body.reminders_enabled, body.reminder_time, user_id),
        ).fetchone()
        if user and changed:
            record_activity(conn, user_id, "account.preferences_updated")
        if user:
            conn.commit()
    if not user:
        raise HTTPException(404, "User not found.")
    return user


@app.patch("/api/me/profile")
def update_profile(body: ProfileUpdateIn, user_id: str = Depends(get_current_user)):
    with db() as conn:
        user = conn.execute(
            """update users
               set display_name = %s, nickname = %s, location = %s
               where user_id = %s
               returning username, display_name, nickname, profile_picture, location,
                         target_sleep_hours, worst_habit, daily_study_limit_hours,
                         reminders_enabled, reminder_time, affection_points, current_mood_state""",
            (body.display_name, body.nickname, body.location, user_id),
        ).fetchone()
        if user:
            record_activity(conn, user_id, "account.profile_updated")
            conn.commit()
    if not user:
        raise HTTPException(404, "User not found.")
    return user


@app.put("/api/me/profile-picture")
def update_profile_picture(body: ProfilePictureIn, user_id: str = Depends(get_current_user)):
    configure_cloudinary()
    try:
        uploaded = cloudinary.uploader.upload(
            body.image,
            folder="aura/profile-pictures",
            public_id=uuid4().hex,
            overwrite=False,
            resource_type="image",
            transformation=[{"width": 512, "height": 512, "crop": "limit"}],
        )
    except cloudinary.exceptions.Error as exc:
        logger.exception("cloudinary_profile_picture_upload_failed user_id=%s", user_id)
        raise HTTPException(502, "Could not upload the profile picture.") from exc

    picture_url = uploaded.get("secure_url")
    public_id = uploaded.get("public_id")
    if not picture_url or not picture_url.startswith("https://") or not public_id:
        if public_id:
            destroy_cloudinary_asset(public_id)
        raise HTTPException(502, "Cloudinary returned an invalid profile picture.")

    try:
        with db() as conn:
            existing = conn.execute(
                "select profile_picture_public_id from users where user_id = %s",
                (user_id,),
            ).fetchone()
            if existing:
                conn.execute(
                    """update users set profile_picture = %s, profile_picture_public_id = %s
                       where user_id = %s""",
                    (picture_url, public_id, user_id),
                )
                record_activity(conn, user_id, "account.profile_picture_changed")
                conn.commit()
    except psycopg.Error as exc:
        destroy_cloudinary_asset(public_id)
        logger.exception("profile_picture_database_update_failed user_id=%s", user_id)
        raise HTTPException(503, "Could not save the profile picture.") from exc

    if not existing:
        destroy_cloudinary_asset(public_id)
        raise HTTPException(404, "User not found.")
    previous_public_id = existing["profile_picture_public_id"]
    if previous_public_id and previous_public_id != public_id:
        destroy_cloudinary_asset(previous_public_id)
    return {"profile_picture": picture_url}


@app.delete("/api/me/profile-picture")
def delete_profile_picture(user_id: str = Depends(get_current_user)):
    try:
        with db() as conn:
            user = conn.execute(
                "select profile_picture_public_id from users where user_id = %s",
                (user_id,),
            ).fetchone()
            if user:
                conn.execute(
                    """update users set profile_picture = null, profile_picture_public_id = null
                       where user_id = %s""",
                    (user_id,),
                )
                record_activity(conn, user_id, "account.profile_picture_changed")
            conn.commit()
    except psycopg.Error as exc:
        logger.exception("profile_picture_database_delete_failed user_id=%s", user_id)
        raise HTTPException(503, "Could not remove the profile picture.") from exc
    if not user:
        raise HTTPException(404, "User not found.")
    if user["profile_picture_public_id"]:
        destroy_cloudinary_asset(user["profile_picture_public_id"])
    return {"profile_picture": None}


@app.post("/api/history/reset")
def reset_history(body: ResetHistoryIn, user_id: str = Depends(get_current_user)):
    with db() as conn:
        user = conn.execute(
            "select password_hash from users where user_id = %s", (user_id,)
        ).fetchone()
        if not user:
            raise HTTPException(404, "User not found.")
        if not verify_password(body.password, user["password_hash"]):
            raise HTTPException(400, "Password confirmation failed.")

        warehouse = conn.execute(
            "select to_regclass('public.fact_daily_checkin') is not null as present"
        ).fetchone()
        if warehouse and warehouse["present"]:
            conn.execute(
                """delete from fact_daily_checkin
                   where sleep_id in (select sleep_id from sleep_logs where user_id = %s)""",
                (user_id,),
            )
        conn.execute("delete from sleep_logs where user_id = %s", (user_id,))
        conn.execute("delete from focus_sessions where user_id = %s", (user_id,))
        conn.execute("delete from companion_actions where user_id = %s", (user_id,))
        conn.execute("delete from user_activity_events where user_id = %s", (user_id,))
        record_activity(conn, user_id, "account.history_reset")
        conn.execute(
            """update users set affection_points = 0, current_mood_state = 'neutral'
               where user_id = %s""",
            (user_id,),
        )
        conn.commit()
    return {"status": "reset"}


@app.delete("/api/me")
def delete_me(body: DeleteAccountIn, user_id: str = Depends(get_current_user)):
    with db() as conn:
        user = conn.execute(
            "select password_hash, profile_picture_public_id from users where user_id = %s",
            (user_id,),
        ).fetchone()
        if not user:
            raise HTTPException(404, "User not found.")
        if not verify_password(body.password, user["password_hash"]):
            raise HTTPException(400, "Password confirmation failed.")

        warehouse = conn.execute(
            "select to_regclass('public.fact_daily_checkin') is not null as present"
        ).fetchone()
        if warehouse and warehouse["present"]:
            conn.execute(
                """delete from fact_daily_checkin
                   where sleep_id in (select sleep_id from sleep_logs where user_id = %s)""",
                (user_id,),
            )
        conn.execute("delete from users where user_id = %s", (user_id,))
        conn.commit()
    if user["profile_picture_public_id"]:
        destroy_cloudinary_asset(user["profile_picture_public_id"])
    return {"status": "deleted"}


# =====================  REQUEST MODELS  =====================
class SleepIn(BaseModel):
    hours_slept: float = Field(ge=0, le=24)
    caffeine_cups: int = Field(default=0, ge=0, le=20)
    log_date: Optional[date] = None

    @field_validator("log_date")
    @classmethod
    def reject_future_log_date(cls, value):
        if value is not None and value > date.today():
            raise ValueError("log_date cannot be in the future")
        return value


class WeatherLocationIn(BaseModel):
    latitude: Optional[float] = Field(default=None, ge=-90, le=90)
    longitude: Optional[float] = Field(default=None, ge=-180, le=180)
    timezone: Optional[str] = Field(default=None, min_length=1, max_length=64)

    @model_validator(mode="after")
    def require_coordinate_pair(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("latitude and longitude must be provided together")
        return self


class PredictIn(WeatherLocationIn):
    sleep_duration: float = Field(ge=0, le=24)
    study_hours: float = Field(ge=0, le=24)
    screen_time: float = Field(ge=0, le=24)
    caffeine_intake: int = Field(ge=0, le=20)
    sleep_quality: int = Field(ge=1, le=10)


def affection_tier(points: int) -> str:
    if points <= 4:
        return "cold"
    if points <= 14:
        return "neutral"
    return "warm"


# =====================  WEATHER (Open-Meteo, opt-in user location)  =====================
def get_weather_temp_with_status(latitude: Optional[float], longitude: Optional[float]):
    """Return temperature, whether it is live, and whether a cached real reading was used."""
    if latitude is None or longitude is None:
        return 30.0, False, False
    try:
        r = httpx.get(
            "https://api.open-meteo.com/v1/forecast",
            params={"latitude": latitude, "longitude": longitude, "current": "temperature_2m"},
            timeout=5,
        )
        r.raise_for_status()
        temp = float(r.json()["current"]["temperature_2m"])
        if not math.isfinite(temp):
            raise ValueError("Open-Meteo returned a non-finite temperature.")
        current_weather_cache.put(latitude, longitude, temp)
        return temp, True, False
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as e:
        logging.getLogger("aura.weather").warning(
            "Open-Meteo current weather unavailable (%s)", type(e).__name__
        )
        cached = current_weather_cache.get(latitude, longitude)
        return (cached if cached is not None else 30.0), False, cached is not None


def get_weather_temp(latitude: Optional[float], longitude: Optional[float]):
    """Compatibility wrapper used by the Miku API."""
    temp, live, _ = get_weather_temp_with_status(latitude, longitude)
    return temp, live


def weather_result(temp: float, live: bool, cached: bool) -> dict:
    return {
        "temperature_c": temp if live or cached else None,
        "weather_live": live,
        "weather_cached": cached,
    }


# =====================  PROTECTED ENDPOINTS  =====================
def build_dashboard(user_id: str) -> dict:
    with db() as conn:
        row = conn.execute(
            "select * from v_dashboard_today where user_id = %s", (user_id,)
        ).fetchone()
        history = conn.execute(
            """select log_date, hours_slept, calculated_sleep_debt
               from sleep_logs where user_id = %s
               order by log_date desc limit 7""",
            (user_id,),
        ).fetchall()
    if not row:
        raise HTTPException(404, "user not found")
    row["companion_message"] = None
    row["history"] = list(reversed(history))
    return row


@app.get("/api/dashboard")
def dashboard(user_id: str = Depends(get_current_user)):
    return build_dashboard(user_id)


@app.get("/api/calendar")
def calendar(
    year: int = Query(..., ge=2000, le=2100),
    month: int = Query(..., ge=1, le=12),
    user_id: str = Depends(get_current_user),
):
    """Return this user's saved daily entries for one calendar month."""
    start = date(year, month, 1)
    end = date(year + (month == 12), month % 12 + 1, 1)
    with db() as conn:
        rows = conn.execute(
            """select log_date, hours_slept, sleep_quality, study_hours, screen_time,
                      caffeine_cups, temperature_c, risk_level, calculated_sleep_debt
               from sleep_logs
               where user_id = %s and log_date >= %s and log_date < %s
               order by log_date""",
            (user_id, start, end),
        ).fetchall()
    days = []
    for row in rows:
        level = row["risk_level"]
        days.append({
            "log_date": row["log_date"].isoformat(),
            "hours_slept": float(row["hours_slept"]),
            "sleep_quality": row["sleep_quality"],
            "study_hours": float(row["study_hours"]) if row["study_hours"] is not None else None,
            "screen_time": float(row["screen_time"]) if row["screen_time"] is not None else None,
            "caffeine_cups": row["caffeine_cups"],
            "temperature_c": float(row["temperature_c"]) if row["temperature_c"] is not None else None,
            "risk_level": level,
            "risk_label": RISK_LABELS.get(level),
            "calculated_sleep_debt": (
                float(row["calculated_sleep_debt"])
                if row["calculated_sleep_debt"] is not None else None
            ),
        })
    return {"year": year, "month": month, "days": days}


def recompute_sleep_history(conn, user_id: str, from_date: date) -> None:
    """Recalculate rolling debt after an edited or deleted check-in."""
    rows = conn.execute(
        """select sleep_id, hours_slept from sleep_logs
           where user_id = %s and log_date >= %s order by log_date""",
        (user_id, from_date),
    ).fetchall()
    for row in rows:
        conn.execute(
            "update sleep_logs set hours_slept = %s where sleep_id = %s",
            (row["hours_slept"], row["sleep_id"]),
        )
    if not rows:
        latest = conn.execute(
            """select sleep_id, hours_slept from sleep_logs
               where user_id = %s order by log_date desc limit 1""",
            (user_id,),
        ).fetchone()
        if latest:
            conn.execute(
                "update sleep_logs set hours_slept = %s where sleep_id = %s",
                (latest["hours_slept"], latest["sleep_id"]),
            )
        else:
            conn.execute(
                "update users set current_mood_state = 'neutral' where user_id = %s",
                (user_id,),
            )


@app.delete("/api/checkin/{log_date}")
def delete_checkin(log_date: date, user_id: str = Depends(get_current_user)):
    if log_date > date.today():
        raise HTTPException(422, "log_date cannot be in the future")
    with db() as conn:
        removed = conn.execute(
            """delete from sleep_logs where user_id = %s and log_date = %s
               returning hours_slept""",
            (user_id, log_date),
        ).fetchone()
        if not removed:
            raise HTTPException(404, "No check-in exists for that date.")
        user = conn.execute(
            "select target_sleep_hours from users where user_id = %s", (user_id,)
        ).fetchone()
        if user and float(removed["hours_slept"]) >= float(user["target_sleep_hours"]):
            conn.execute(
                """update users set affection_points = greatest(0, affection_points - 2)
                   where user_id = %s""",
                (user_id,),
            )
        recompute_sleep_history(conn, user_id, log_date)
        record_activity(conn, user_id, "checkin.deleted")
        conn.commit()
    return {"status": "deleted", "log_date": log_date.isoformat(), "dashboard": build_dashboard(user_id)}


@app.get("/api/history/export")
def export_history(user_id: str = Depends(get_current_user)):
    """Download only the logged-in user's complete check-in history as CSV."""
    with db() as conn:
        rows = conn.execute(
            """select log_date, hours_slept, sleep_quality, study_hours, screen_time,
                      caffeine_cups, temperature_c, risk_level, calculated_sleep_debt
               from sleep_logs where user_id = %s order by log_date""",
            (user_id,),
        ).fetchall()
        record_activity(conn, user_id, "account.history_exported")
        conn.commit()
    output = io.StringIO(newline="")
    columns = [
        "log_date", "hours_slept", "sleep_quality", "study_hours", "screen_time",
        "caffeine_cups", "temperature_c", "risk_level", "calculated_sleep_debt",
    ]
    writer = csv.DictWriter(output, fieldnames=columns)
    writer.writeheader()
    for row in rows:
        writer.writerow({**row, "log_date": row["log_date"].isoformat()})
    return Response(
        content=output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="aura-checkins.csv"'},
    )


@app.get("/api/history/trends")
def history_trends(
    from_date: date = Query(...),
    to_date: date = Query(...),
    user_id: str = Depends(get_current_user),
):
    if from_date > to_date:
        raise HTTPException(422, "from_date must be on or before to_date")
    if (to_date - from_date).days > 366 * 5:
        raise HTTPException(422, "Date range cannot exceed five years")
    with db() as conn:
        rows = conn.execute(
            """select log_date, hours_slept, sleep_quality, study_hours, screen_time,
                      caffeine_cups, risk_level
               from sleep_logs
               where user_id = %s and log_date >= %s and log_date <= %s
               order by log_date""",
            (user_id, from_date, to_date),
        ).fetchall()
    return {
        "from_date": from_date.isoformat(),
        "to_date": to_date.isoformat(),
        "days": [
            {
                "log_date": row["log_date"].isoformat(),
                "hours_slept": float(row["hours_slept"]),
                "sleep_quality": row["sleep_quality"],
                "study_hours": float(row["study_hours"]) if row["study_hours"] is not None else None,
                "screen_time": float(row["screen_time"]) if row["screen_time"] is not None else None,
                "caffeine_cups": row["caffeine_cups"],
                "risk_level": row["risk_level"],
                "risk_label": RISK_LABELS.get(row["risk_level"]),
            }
            for row in rows
        ],
    }


@app.get("/api/focus-sessions")
def focus_sessions(
    from_date: Optional[date] = Query(None),
    to_date: Optional[date] = Query(None),
    user_id: str = Depends(get_current_user),
):
    end = to_date or date.today()
    start = from_date or end - timedelta(days=30)
    if start > end:
        raise HTTPException(422, "from_date must be on or before to_date")
    with db() as conn:
        rows = conn.execute(
            """select session_id, log_date, started_at, duration_seconds, label
               from focus_sessions
               where user_id = %s and log_date >= %s and log_date <= %s
               order by started_at desc limit 200""",
            (user_id, start, end),
        ).fetchall()
    return {
        "from_date": start.isoformat(),
        "to_date": end.isoformat(),
        "sessions": [
            {
                "session_id": str(row["session_id"]),
                "log_date": row["log_date"].isoformat(),
                "started_at": row["started_at"].isoformat(),
                "duration_seconds": row["duration_seconds"],
                "label": row["label"],
            }
            for row in rows
        ],
    }


@app.post("/api/focus-sessions", status_code=201)
def create_focus_session(body: FocusSessionIn, user_id: str = Depends(get_current_user)):
    with db() as conn:
        row = conn.execute(
            """insert into focus_sessions
                   (user_id, log_date, started_at, duration_seconds, label)
               values (%s, %s, %s, %s, %s)
               returning session_id, log_date, started_at, duration_seconds, label""",
            (user_id, body.log_date, body.started_at, body.duration_seconds, body.label.strip()),
        ).fetchone()
        conn.commit()
    return {
        "session_id": str(row["session_id"]),
        "log_date": row["log_date"].isoformat(),
        "started_at": row["started_at"].isoformat(),
        "duration_seconds": row["duration_seconds"],
        "label": row["label"],
    }


@app.post("/api/sleep")
def log_sleep(body: SleepIn, user_id: str = Depends(get_current_user)):
    d = body.log_date or date.today()
    with db() as conn:
        # upsert; the DB triggers compute debt and update mood
        conn.execute(
            """insert into sleep_logs (user_id, log_date, hours_slept, caffeine_cups)
               values (%s, %s, %s, %s)
               on conflict (user_id, log_date)
               do update set hours_slept = excluded.hours_slept,
                             caffeine_cups = excluded.caffeine_cups""",
            (user_id, d, body.hours_slept, body.caffeine_cups),
        )
        record_activity(conn, user_id, "checkin.saved")
        conn.commit()
    return build_dashboard(user_id)


@app.post("/api/predict")
def predict(body: PredictIn, user_id: str = Depends(get_current_user)):
    try:
        temp, weather_ok, weather_cached = get_weather_temp_with_status(
            body.latitude, body.longitude
        )

        # affection points decide how warm AURA sounds
        try:
            with db() as conn:
                u = conn.execute(
                    "select affection_points from users where user_id = %s",
                    (user_id,),
                ).fetchone()
            points = int(u["affection_points"]) if u else 0
        except Exception:
            points = 0
        tier = affection_tier(points)

        row = pd.DataFrame([{
            "Sleep_Duration": body.sleep_duration,
            "Study_Hours": body.study_hours,
            "Screen_Time": body.screen_time,
            "Caffeine_Intake": body.caffeine_intake,
            "Sleep_Quality": body.sleep_quality,
            "Temperature_C": temp,
        }])
        level = int(model.predict(row)[0])
        probs = dict(zip(model.classes_, model.predict_proba(row)[0]))
        return {
            "risk_level": level,
            "risk_label": RISK_LABELS[level],
            "risk_probabilities": {
                RISK_LABELS[int(k)]: round(float(v), 2) for k, v in probs.items()
            },
            **weather_result(temp, weather_ok, weather_cached),
            "affection_points": points,
            "affection_tier": tier,
            "aura_message": None,
            **explain_risk(body, temp),
        }
    except Exception as e:
        raise server_error(e)


# =====================  EXPLAINABLE RISK  =====================
def explain_risk(p: "PredictIn", temp: float) -> dict:
    """Plain-language reasons for the risk level. These mirror the rules used to build the
    burnout label in train_model.py, so they explain the label, not the forest's internals."""
    reasons = []

    if p.sleep_duration < 5.5:
        reasons.append({"factor": "Sleep duration", "detail": f"{p.sleep_duration}h is under 5.5h", "points": 2})
    elif p.sleep_duration < 7.0:
        reasons.append({"factor": "Sleep duration", "detail": f"{p.sleep_duration}h is under 7h", "points": 1})

    if p.sleep_quality <= 4:
        reasons.append({"factor": "Sleep quality", "detail": f"{p.sleep_quality}/10 is 4 or lower", "points": 2})
    elif p.sleep_quality <= 6:
        reasons.append({"factor": "Sleep quality", "detail": f"{p.sleep_quality}/10 is 6 or lower", "points": 1})

    if temp >= 32.0 and p.sleep_duration < 6.5:
        reasons.append({"factor": "Heat", "detail": f"{temp} C with short sleep", "points": 1})

    load = []
    if p.study_hours > 6.0:
        load.append(f"{p.study_hours}h of study")
    if p.caffeine_intake >= 3:
        load.append(f"{p.caffeine_intake} cups of coffee")
    if load:
        reasons.append({"factor": "Workload", "detail": " and ".join(load), "points": 1})

    return {"rule_score": sum(r["points"] for r in reasons), "reasons": reasons}


# =====================  WHAT-IF SIMULATOR  =====================
class WhatIfIn(WeatherLocationIn):
    current: PredictIn                       # what the user entered today
    sleep_delta: float = Field(default=0, ge=-12, le=12)
    study_delta: float = Field(default=0, ge=-12, le=12)
    screen_delta: float = Field(default=0, ge=-12, le=12)
    caffeine_delta: int = Field(default=0, ge=-10, le=10)
    quality_delta: int = Field(default=0, ge=-9, le=9)


def clamp(value, low, high):
    return max(low, min(high, value))


def run_model(p: PredictIn, temp: float):
    """Runs the burnout model once. Returns (risk_level, probabilities by label)."""
    row = pd.DataFrame([{
        "Sleep_Duration": p.sleep_duration,
        "Study_Hours": p.study_hours,
        "Screen_Time": p.screen_time,
        "Caffeine_Intake": p.caffeine_intake,
        "Sleep_Quality": p.sleep_quality,
        "Temperature_C": temp,
    }])
    level = int(model.predict(row)[0])
    probs = dict(zip(model.classes_, model.predict_proba(row)[0]))
    return level, {RISK_LABELS[int(k)]: round(float(v), 2) for k, v in probs.items()}


@app.post("/api/whatif")
def whatif(body: WhatIfIn, user_id: str = Depends(get_current_user)):
    """'What if I slept 2h more / drank 2 fewer coffees?' Re-runs the same model."""
    try:
        temp, weather_ok, weather_cached = get_weather_temp_with_status(
            body.latitude, body.longitude
        )
        c = body.current
        changed = PredictIn(
            sleep_duration=clamp(c.sleep_duration + body.sleep_delta, 0, 24),
            study_hours=clamp(c.study_hours + body.study_delta, 0, 24),
            screen_time=clamp(c.screen_time + body.screen_delta, 0, 24),
            caffeine_intake=clamp(c.caffeine_intake + body.caffeine_delta, 0, 20),
            sleep_quality=clamp(c.sleep_quality + body.quality_delta, 1, 10),
        )
        before_level, before_probs = run_model(c, temp)
        after_level, after_probs = run_model(changed, temp)
        b, a = RISK_LABELS[before_level], RISK_LABELS[after_level]

        return {
            "before": {"risk_label": b, "risk_level": before_level, "risk_probabilities": before_probs},
            "after": {"risk_label": a, "risk_level": after_level, "risk_probabilities": after_probs},
            "changed_inputs": changed.model_dump(),
            **weather_result(temp, weather_ok, weather_cached),
            "aura_message": None,
        }
    except Exception as e:
        raise server_error(e)


# =====================  RECOVERY PLAN (plain math, no ML)  =====================
def recovery_plan(debt: float, target: float) -> dict:
    """How many nights of extra sleep clear the current 7-day sleep debt."""
    if debt <= 0:
        return {"debt_hours": 0, "options": [], "message": "No calculated sleep debt. Keep your routine steady."}
    options = []
    for extra in (1, 2):
        sleep_each_night = min(target + extra, 12)
        real_extra = sleep_each_night - target
        if real_extra > 0 and all(o["sleep_hours_per_night"] != sleep_each_night for o in options):
            options.append({
                "extra_hours_per_night": real_extra,
                "sleep_hours_per_night": sleep_each_night,
                "nights_needed": math.ceil(debt / real_extra),
            })
    best = options[-1] if options else None
    message = (
        f"You owe {debt}h of sleep. Sleep {best['sleep_hours_per_night']}h for "
        f"{best['nights_needed']} night(s) and the debt is gone."
        if best else f"You owe {debt}h of sleep. Start going to bed earlier."
    )
    return {"debt_hours": debt, "options": options, "message": message}


@app.get("/api/recovery")
def recovery(user_id: str = Depends(get_current_user)):
    with db() as conn:
        row = conn.execute(
            "select target_sleep_hours, calculated_sleep_debt from v_dashboard_today where user_id = %s",
            (user_id,),
        ).fetchone()
    if not row:
        raise HTTPException(404, "user not found")
    debt = float(row["calculated_sleep_debt"] or 0)
    target = float(row["target_sleep_hours"])
    return recovery_plan(debt, target)


# =====================  FULL DAILY CHECK-IN  =====================
class CheckinIn(WeatherLocationIn):
    sleep_duration: float = Field(ge=0, le=24)
    study_hours: float = Field(ge=0, le=24)
    screen_time: float = Field(ge=0, le=24)
    caffeine_intake: int = Field(ge=0, le=20)
    sleep_quality: int = Field(ge=1, le=10)
    log_date: Optional[date] = None

    @field_validator("log_date")
    @classmethod
    def reject_future_log_date(cls, value):
        if value is not None and value > date.today():
            raise ValueError("log_date cannot be in the future")
        return value


@app.post("/api/checkin")
def checkin(body: CheckinIn, user_id: str = Depends(get_current_user)):
    """One call for the daily form: saves everything, runs the model, returns AURA's reaction."""
    try:
        temp, weather_ok, weather_cached = get_weather_temp_with_status(
            body.latitude, body.longitude
        )
        p = PredictIn(
            sleep_duration=body.sleep_duration,
            study_hours=body.study_hours,
            screen_time=body.screen_time,
            caffeine_intake=body.caffeine_intake,
            sleep_quality=body.sleep_quality,
        )
        level, probs = run_model(p, temp)
        d = body.log_date or date.today()

        with db() as conn:
            # upsert; the DB triggers compute sleep debt, mood and affection
            conn.execute(
                """insert into sleep_logs
                     (user_id, log_date, hours_slept, caffeine_cups, sleep_quality,
                      study_hours, screen_time, temperature_c, risk_level)
                   values (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                   on conflict (user_id, log_date) do update set
                     hours_slept = excluded.hours_slept,
                     caffeine_cups = excluded.caffeine_cups,
                     sleep_quality = excluded.sleep_quality,
                     study_hours = excluded.study_hours,
                     screen_time = excluded.screen_time,
                     temperature_c = excluded.temperature_c,
                     risk_level = excluded.risk_level""",
                (user_id, d, body.sleep_duration, body.caffeine_intake,
                 body.sleep_quality, body.study_hours, body.screen_time,
                 temp if weather_ok else None, level),
            )
            recompute_sleep_history(conn, user_id, d)
            record_activity(conn, user_id, "checkin.saved")
            conn.commit()
            u = conn.execute(
                "select affection_points from users where user_id = %s", (user_id,)
            ).fetchone()

        points = int(u["affection_points"]) if u else 0
        tier = affection_tier(points)
        return {
            "risk_level": level,
            "risk_label": RISK_LABELS[level],
            "risk_probabilities": probs,
            **weather_result(temp, weather_ok, weather_cached),
            "affection_points": points,
            "affection_tier": tier,
            "aura_message": None,
            **explain_risk(p, temp),
            "dashboard": build_dashboard(user_id),
        }
    except HTTPException:
        raise
    except Exception as e:
        raise server_error(e)


@app.patch("/api/checkin/{log_date}")
def edit_checkin(log_date: date, body: CheckinIn, user_id: str = Depends(get_current_user)):
    if log_date > date.today():
        raise HTTPException(422, "log_date cannot be in the future")
    try:
        p = PredictIn(
            sleep_duration=body.sleep_duration,
            study_hours=body.study_hours,
            screen_time=body.screen_time,
            caffeine_intake=body.caffeine_intake,
            sleep_quality=body.sleep_quality,
        )
        with db() as conn:
            existing = conn.execute(
                """select temperature_c from sleep_logs
                   where user_id = %s and log_date = %s""",
                (user_id, log_date),
            ).fetchone()
            if not existing:
                raise HTTPException(404, "No check-in exists for that date.")
            # Preserve the original day's weather instead of replacing it with today's fallback.
            temperature = float(existing["temperature_c"]) if existing["temperature_c"] is not None else 30.0
            level, probabilities = run_model(p, temperature)
            conn.execute(
                """update sleep_logs
                   set hours_slept = %s, caffeine_cups = %s, sleep_quality = %s,
                       study_hours = %s, screen_time = %s, risk_level = %s
                   where user_id = %s and log_date = %s""",
                (body.sleep_duration, body.caffeine_intake, body.sleep_quality,
                 body.study_hours, body.screen_time, level, user_id, log_date),
            )
            recompute_sleep_history(conn, user_id, log_date)
            record_activity(conn, user_id, "checkin.updated")
            conn.commit()
        return {
            "status": "updated",
            "log_date": log_date.isoformat(),
            "risk_level": level,
            "risk_label": RISK_LABELS[level],
            "risk_probabilities": probabilities,
            "dashboard": build_dashboard(user_id),
        }
    except HTTPException:
        raise
    except Exception as e:
        raise server_error(e)


# =====================  INSIGHTS (3-day recap + personal patterns)  =====================
RECAP_LOGS = 3             # recap looks at the last 3 check-ins
MIN_LOGS_FOR_PATTERNS = 7  # pattern insights unlock after this many check-ins
MIN_PER_GROUP = 2          # days needed on each side of a comparison
HIGH_CAFFEINE = 3          # cups per day counted as "high"
HOT_C = 32.0               # temperature counted as a hot day
DAY_NAMES = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]  # Postgres dow: 0 = Sunday
NOT_CAUSE = " This is an association in your logged data, not evidence of cause."


def num(x):
    return None if x is None else round(float(x), 1)


def build_recap(rows: list) -> dict:
    """rows: the latest check-ins, newest first."""
    if len(rows) < RECAP_LOGS:
        need = RECAP_LOGS - len(rows)
        return {
            "status": "locked",
            "logs_have": len(rows),
            "logs_needed": RECAP_LOGS,
            "message": f"Complete {need} more check-in(s) to unlock the three-day recap.",
        }
    rows = list(reversed(rows))  # oldest first
    sleeps = [float(r["hours_slept"]) for r in rows]
    qualities = [r["sleep_quality"] for r in rows if r["sleep_quality"] is not None]
    studies = [float(r["study_hours"]) for r in rows if r["study_hours"] is not None]
    cups = [r["caffeine_cups"] for r in rows]

    best = max(rows, key=lambda r: float(r["hours_slept"]))
    worst = min(rows, key=lambda r: float(r["hours_slept"]))

    debt_first = float(rows[0]["calculated_sleep_debt"] or 0)
    debt_last = float(rows[-1]["calculated_sleep_debt"] or 0)
    if debt_last < debt_first - 0.5:
        debt_trend = "shrinking"
    elif debt_last > debt_first + 0.5:
        debt_trend = "growing"
    else:
        debt_trend = "steady"

    risk_first, risk_last = rows[0]["risk_level"], rows[-1]["risk_level"]
    if risk_first is None or risk_last is None:
        risk_trend = None
    elif risk_last < risk_first:
        risk_trend = "improving"
    elif risk_last > risk_first:
        risk_trend = "getting worse"
    else:
        risk_trend = "steady"

    avg_sleep = num(sum(sleeps) / len(sleeps))
    message = f"Across the latest {RECAP_LOGS} check-ins, average sleep was {avg_sleep} hours. Recorded sleep debt is {debt_trend}."
    if risk_trend:
        message += f" The estimated burnout-risk trend is {risk_trend}."

    return {
        "status": "ready",
        "from_date": rows[0]["log_date"].isoformat(),
        "to_date": rows[-1]["log_date"].isoformat(),
        "avg_sleep_hours": avg_sleep,
        "avg_sleep_quality": num(sum(qualities) / len(qualities)) if qualities else None,
        "avg_study_hours": num(sum(studies) / len(studies)) if studies else None,
        "avg_caffeine_cups": num(sum(cups) / len(cups)),
        "best_day": {"date": best["log_date"].isoformat(), "hours_slept": num(best["hours_slept"])},
        "worst_day": {"date": worst["log_date"].isoformat(), "hours_slept": num(worst["hours_slept"])},
        "sleep_debt_trend": debt_trend,
        "risk_trend": risk_trend,
        "message": message,
    }


def build_weekly_recap(current_rows: list, previous_rows: list, target_sleep_hours: float) -> dict:
    """Summarize logged sleep without implying a cause or treating missing days as failures."""
    if not current_rows:
        return {
            "status": "empty",
            "checkins": 0,
            "message": "The weekly recap will become available after the next check-in.",
            "small_win": None,
            "sleep_change_hours": None,
        }

    sleeps = [float(row["hours_slept"]) for row in current_rows]
    average = num(sum(sleeps) / len(sleeps))
    met_target = sum(sleep >= target_sleep_hours for sleep in sleeps)
    best = max(current_rows, key=lambda row: float(row["hours_slept"]))
    status = "ready" if len(current_rows) >= MIN_PER_GROUP + 1 else "building"
    message = (
        f"{len(current_rows)} check-in(s) were recorded this week, with an average of {average} hours of sleep. "
        f"The {target_sleep_hours:g}-hour sleep target was met on {met_target} logged night(s)."
    )
    sleep_change = None
    if len(current_rows) >= MIN_PER_GROUP + 1 and len(previous_rows) >= MIN_PER_GROUP + 1:
        previous_average = sum(float(row["hours_slept"]) for row in previous_rows) / len(previous_rows)
        sleep_change = num(sum(sleeps) / len(sleeps) - previous_average)
        if sleep_change:
            direction = "up" if sleep_change > 0 else "down"
            message += f" Your average was {direction} by {abs(sleep_change)}h compared with the prior week."
        else:
            message += " Your average was about the same as the prior week."

    small_win = (
        f"The sleep target was met on {met_target} logged night(s)."
        if met_target
        else "A check-in was recorded this week, establishing a baseline for future comparison."
    )
    return {
        "status": status,
        "checkins": len(current_rows),
        "average_sleep_hours": average,
        "target_sleep_hours": target_sleep_hours,
        "nights_at_target": met_target,
        "best_night": {
            "date": best["log_date"].isoformat(),
            "hours_slept": num(best["hours_slept"]),
        },
        "sleep_change_hours": sleep_change,
        "message": message,
        "small_win": small_win,
    }


def compare_groups(key, title, a, b, label_a, label_b, unit, higher_is_better=True):
    """a / b are dicts with n and avg (e.g. high-caffeine days vs other days)."""
    if a["n"] < MIN_PER_GROUP or b["n"] < MIN_PER_GROUP:
        return {
            "key": key, "title": title, "status": "locked",
            "text": f"Not enough data yet: {a['n']} {label_a} day(s) and {b['n']} {label_b} day(s) so far (need {MIN_PER_GROUP} of each).",
        }
    avg_a, avg_b = float(a["avg"]), float(b["avg"])
    diff = round(abs(avg_a - avg_b), 1)
    data = {label_a: num(avg_a), label_b: num(avg_b), "difference": diff}
    if diff < 0.5:
        text = f"No clear difference: {label_a} days average {num(avg_a)}{unit}, {label_b} days {num(avg_b)}{unit}."
    else:
        word = "lower" if avg_a < avg_b else "higher"
        text = (f"On {label_a} days your average is {num(avg_a)}{unit} versus {num(avg_b)}{unit} "
                f"on {label_b} days ({diff}{unit} {word}).{NOT_CAUSE}")
    return {"key": key, "title": title, "status": "ready", "text": text, "data": data}


def build_weekday_pattern(days: list) -> dict:
    """days: weekdays that have enough logs, as dicts with dow, n, avg_sleep."""
    title = "Best and worst day of the week"
    if len(days) < 2:
        return {"key": "weekday", "title": title, "status": "locked",
                "text": f"Not enough data yet: need at least 2 different weekdays with {MIN_PER_GROUP}+ check-ins each."}
    best = max(days, key=lambda d: float(d["avg_sleep"]))
    worst = min(days, key=lambda d: float(d["avg_sleep"]))
    return {
        "key": "weekday", "title": title, "status": "ready",
        "text": (f"You sleep the most on {DAY_NAMES[best['dow']]}s (avg {num(best['avg_sleep'])}h) "
                 f"and the least on {DAY_NAMES[worst['dow']]}s (avg {num(worst['avg_sleep'])}h)."),
        "data": {
            "best_day": DAY_NAMES[best["dow"]], "best_avg_sleep": num(best["avg_sleep"]),
            "worst_day": DAY_NAMES[worst["dow"]], "worst_avg_sleep": num(worst["avg_sleep"]),
        },
    }


def build_patterns(total: int, caf: dict, heat: dict, days: list) -> list:
    if total < MIN_LOGS_FOR_PATTERNS:
        text = f"Pattern insights unlock at {MIN_LOGS_FOR_PATTERNS} check-ins. You have {total}."
        return [
            {"key": k, "title": t, "status": "locked", "text": text}
            for k, t in (("caffeine", "Caffeine vs sleep quality"),
                         ("heat", "Hot days vs sleep"),
                         ("weekday", "Best and worst day of the week"))
        ]
    return [
        compare_groups(
            "caffeine", "Caffeine vs sleep quality",
            {"n": caf["high_n"], "avg": caf["high_avg"]}, {"n": caf["low_n"], "avg": caf["low_avg"]},
            f"{HIGH_CAFFEINE}+ coffee", "other", "/10",
        ),
        compare_groups(
            "heat", "Hot days vs sleep",
            {"n": heat["hot_n"], "avg": heat["hot_avg"]}, {"n": heat["cool_n"], "avg": heat["cool_avg"]},
            f"hot ({int(HOT_C)}°C+)", "cooler", "h",
        ),
        build_weekday_pattern(days),
    ]


@app.get("/api/insights")
def insights(user_id: str = Depends(get_current_user)):
    today = date.today()
    with db() as conn:
        total = conn.execute(
            "select count(*) as n from sleep_logs where user_id = %s", (user_id,)
        ).fetchone()["n"]

        user = conn.execute(
            "select target_sleep_hours from users where user_id = %s", (user_id,)
        ).fetchone()
        if not user:
            raise HTTPException(404, "User not found.")
        weekly_rows = conn.execute(
            """select log_date, hours_slept from sleep_logs
               where user_id = %s and log_date >= %s and log_date <= %s
               order by log_date""",
            (user_id, today - timedelta(days=13), today),
        ).fetchall()

        last_logs = conn.execute(
            """select log_date, hours_slept, sleep_quality, study_hours, caffeine_cups,
                      calculated_sleep_debt, risk_level
               from sleep_logs where user_id = %s
               order by log_date desc limit %s""",
            (user_id, RECAP_LOGS),
        ).fetchall()

        # SQL aggregations: compare two groups of days with FILTER
        caf = conn.execute(
            """select count(*) filter (where caffeine_cups >= %s)  as high_n,
                      avg(sleep_quality) filter (where caffeine_cups >= %s) as high_avg,
                      count(*) filter (where caffeine_cups < %s)   as low_n,
                      avg(sleep_quality) filter (where caffeine_cups < %s)  as low_avg
               from sleep_logs
               where user_id = %s and sleep_quality is not null""",
            (HIGH_CAFFEINE, HIGH_CAFFEINE, HIGH_CAFFEINE, HIGH_CAFFEINE, user_id),
        ).fetchone()

        heat = conn.execute(
            """select count(*) filter (where temperature_c >= %s)  as hot_n,
                      avg(hours_slept) filter (where temperature_c >= %s) as hot_avg,
                      count(*) filter (where temperature_c < %s)   as cool_n,
                      avg(hours_slept) filter (where temperature_c < %s)  as cool_avg
               from sleep_logs
               where user_id = %s and temperature_c is not null""",
            (HOT_C, HOT_C, HOT_C, HOT_C, user_id),
        ).fetchone()

        days = conn.execute(
            """select extract(dow from log_date)::int as dow,
                      count(*) as n,
                      avg(hours_slept) as avg_sleep
               from sleep_logs where user_id = %s
               group by 1 having count(*) >= %s""",
            (user_id, MIN_PER_GROUP),
        ).fetchall()

    current_week = [row for row in weekly_rows if row["log_date"] >= today - timedelta(days=6)]
    previous_week = [
        row for row in weekly_rows
        if today - timedelta(days=13) <= row["log_date"] < today - timedelta(days=6)
    ]
    return {
        "total_logs": total,
        "recap": build_recap(last_logs),
        "weekly_recap": build_weekly_recap(
            current_week, previous_week, float(user["target_sleep_hours"])
        ),
        "patterns_unlock_at": MIN_LOGS_FOR_PATTERNS,
        "patterns": build_patterns(total, caf, heat, days),
    }


def companion_action_payload(row: dict, today: Optional[date] = None) -> dict:
    today = today or date.today()
    experiment_days = row["experiment_days"]
    can_rate = False
    days_remaining = None
    if experiment_days is not None and row["status"] == "active":
        rate_date = row["created_on"] + timedelta(days=experiment_days)
        days_remaining = max(0, (rate_date - today).days)
        can_rate = days_remaining == 0
    return {
        "id": str(row["action_id"]),
        "title": row["title"],
        "category": row["category"],
        "action_type": row["action_type"],
        "status": row["status"],
        "created_on": row["created_on"].isoformat(),
        "planned_for": row["planned_for"].isoformat() if row["planned_for"] else None,
        "experiment_days": experiment_days,
        "days_remaining": days_remaining,
        "can_rate": can_rate,
        "outcome": row["outcome"],
        "completed_on": row["completed_on"].isoformat() if row["completed_on"] else None,
    }


ACTION_RETURNING = (
    "action_id, title, category, action_type, status, created_on, planned_for, "
    "experiment_days, outcome, completed_on"
)


@app.get("/api/companion/actions")
def companion_actions(user_id: str = Depends(get_current_user)):
    with db() as conn:
        rows = conn.execute(
            f"""select {ACTION_RETURNING} from companion_actions
                where user_id = %s and status in ('active', 'done')
                order by case when status = 'active' then 0 else 1 end,
                         coalesce(completed_on, created_on) desc
                limit 32""",
            (user_id,),
        ).fetchall()
        wins_count = conn.execute(
            """select count(*) as n from companion_actions
               where user_id = %s and status = 'done'""",
            (user_id,),
        ).fetchone()["n"]
    actions = [companion_action_payload(row) for row in rows]
    wins = [action for action in actions if action["status"] == "done"][:5]
    return {"actions": actions, "wins_count": wins_count, "wins": wins}


@app.post("/api/companion/actions", status_code=201)
def create_companion_action(body: CompanionActionCreate, user_id: str = Depends(get_current_user)):
    try:
        with db() as conn:
            row = conn.execute(
                f"""insert into companion_actions
                        (user_id, title, category, action_type, planned_for, experiment_days)
                    values (%s, %s, %s, %s, %s, %s)
                    returning {ACTION_RETURNING}""",
                (user_id, body.title, body.category, body.action_type,
                 body.planned_for, body.experiment_days),
            ).fetchone()
            conn.commit()
        return companion_action_payload(row)
    except psycopg.errors.UniqueViolation as exc:
        label = "experiment" if body.action_type == "experiment" else "tomorrow plan"
        raise HTTPException(409, f"You already have an active {label}. Finish or skip it first.") from exc
    except Exception as exc:
        raise server_error(exc)


@app.patch("/api/companion/actions/{action_id}")
def update_companion_action(
    action_id: UUID,
    body: CompanionActionUpdate,
    user_id: str = Depends(get_current_user),
):
    with db() as conn:
        current = conn.execute(
            f"""select {ACTION_RETURNING} from companion_actions
                where action_id = %s and user_id = %s for update""",
            (action_id, user_id),
        ).fetchone()
        if not current:
            raise HTTPException(404, "Action not found.")
        if current["status"] != "active":
            raise HTTPException(409, "This action is no longer active.")

        if body.outcome:
            if current["action_type"] != "experiment":
                raise HTTPException(422, "Only experiments can have an outcome.")
            rate_date = current["created_on"] + timedelta(days=current["experiment_days"])
            if date.today() < rate_date:
                raise HTTPException(409, "Finish the experiment period before rating it.")
            row = conn.execute(
                f"""update companion_actions
                    set status = 'done', outcome = %s, completed_on = current_date
                    where action_id = %s and user_id = %s
                    returning {ACTION_RETURNING}""",
                (body.outcome, action_id, user_id),
            ).fetchone()
        else:
            row = conn.execute(
                f"""update companion_actions
                    set status = %s,
                        completed_on = case when %s = 'done' then current_date else null end
                    where action_id = %s and user_id = %s
                    returning {ACTION_RETURNING}""",
                (body.status, body.status, action_id, user_id),
            ).fetchone()
        conn.commit()
    return companion_action_payload(row)


# =====================  FORECAST-AWARE BEDTIME  =====================
HOT_NIGHT_C = 28.0       # average evening temperature that counts as hot
HUMID_NIGHT_PCT = 80.0   # average evening humidity that counts as humid


import time as _time

_FORECAST_CACHE = {}
_FORECAST_TTL_SECONDS = 900


def get_tonight_forecast(latitude: Optional[float], longitude: Optional[float], timezone_name: Optional[str]):
    """Cached wrapper: reuse a live forecast for 15 minutes to avoid repeated Open-Meteo calls."""
    if latitude is None or longitude is None:
        return None, None, False
    key = (round(latitude, 2), round(longitude, 2), timezone_name or "auto")
    now = _time.monotonic()
    hit = _FORECAST_CACHE.get(key)
    if hit and now - hit[0] < _FORECAST_TTL_SECONDS:
        return hit[1]
    result = _fetch_tonight_forecast(latitude, longitude, timezone_name)
    if result[2]:
        _FORECAST_CACHE[key] = (now, result)
    return result


def _fetch_tonight_forecast(latitude: Optional[float], longitude: Optional[float], timezone_name: Optional[str]):
    """Average forecast temperature and humidity for 9 to 11 PM at the supplied location.
    Returns (avg_temp_c, avg_humidity_pct, live). live is False if the call failed."""
    if latitude is None or longitude is None:
        return None, None, False
    try:
        r = httpx.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": latitude,
                "longitude": longitude,
                "hourly": "temperature_2m,relative_humidity_2m",
                "forecast_days": 2,
                "timezone": timezone_name or "auto",
            },
            timeout=5,
        )
        r.raise_for_status()
        payload = r.json()
        hourly = payload["hourly"]
        utc_offset = int(payload.get("utc_offset_seconds", 0))
        today = (datetime.now(timezone.utc) + timedelta(seconds=utc_offset)).date().isoformat()
        wanted = {f"{today}T{hh}:00" for hh in ("21", "22", "23")}
        temps, hums = [], []
        for t, temp, hum in zip(
            hourly["time"], hourly["temperature_2m"], hourly["relative_humidity_2m"]
        ):
            if t in wanted and temp is not None and hum is not None:
                temps.append(temp)
                hums.append(hum)
        if not temps:
            return None, None, False
        return round(sum(temps) / len(temps), 1), round(sum(hums) / len(hums)), True
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as e:
        logging.getLogger("aura.weather").warning(
            "Open-Meteo bedtime forecast unavailable (%s)", type(e).__name__
        )
        return None, None, False


def compute_bedtime(wake_time: str, target: float, debt: float, avg_temp, avg_humidity) -> dict:
    """Bedtime = wake time - sleep target - extra time for sleep debt - extra for a hot, humid night.
    These adjustments are simple heuristics, not medical rules."""
    h, m = map(int, wake_time.split(":"))
    wake_min = h * 60 + m
    debt_min = round(min(debt / 8, 1.0) * 60)   # up to 1 hour extra when the debt is large
    hot_humid = (
        avg_temp is not None
        and avg_humidity is not None
        and avg_temp >= HOT_NIGHT_C
        and avg_humidity >= HUMID_NIGHT_PCT
    )
    heat_min = 30 if hot_humid else 0           # hot, humid nights make it harder to fall asleep
    total_min = round(target * 60) + debt_min + heat_min
    bed_min = (wake_min - total_min) % 1440
    bed_min = (round(bed_min / 5) * 5) % 1440   # nearest 5 minutes
    return {
        "bedtime": f"{bed_min // 60:02d}:{bed_min % 60:02d}",
        "target_sleep_hours": target,
        "debt_adjustment_min": debt_min,
        "heat_adjustment_min": heat_min,
        "hot_humid_night": hot_humid,
    }


@app.get("/api/bedtime")
def bedtime(
    wake_time: str = Query("07:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$"),
    latitude: Optional[float] = Query(None, ge=-90, le=90),
    longitude: Optional[float] = Query(None, ge=-180, le=180),
    timezone_name: Optional[str] = Query(None, alias="timezone", min_length=1, max_length=64),
    user_id: str = Depends(get_current_user),
):
    """Recommended bedtime for tonight, based on the user's target, sleep debt and tonight's forecast."""
    with db() as conn:
        row = conn.execute(
            "select target_sleep_hours, calculated_sleep_debt from v_dashboard_today where user_id = %s",
            (user_id,),
        ).fetchone()
    if not row:
        raise HTTPException(404, "user not found")

    target = float(row["target_sleep_hours"])
    debt = float(row["calculated_sleep_debt"] or 0)
    if (latitude is None) != (longitude is None):
        raise HTTPException(422, "latitude and longitude must be provided together")
    avg_temp, avg_humidity, live = get_tonight_forecast(latitude, longitude, timezone_name)
    plan = compute_bedtime(wake_time, target, debt, avg_temp, avg_humidity)

    reasons = []
    if plan["debt_adjustment_min"]:
        reasons.append(f"you owe {debt}h of sleep")
    if plan["hot_humid_night"]:
        reasons.append(f"tonight is hot and humid ({avg_temp} C, {avg_humidity}% humidity)")
    because = (" That is earlier because " + " and ".join(reasons) + ".") if reasons else ""
    message = f"Recommended bedtime: be in bed by {plan['bedtime']} to wake up at {wake_time}.{because}"
    if not live:
        message += " (No live forecast, so I ignored the weather.)"

    return {
        **plan,
        "wake_time": wake_time,
        "sleep_debt_hours": debt,
        "forecast": {"avg_temp_c": avg_temp, "avg_humidity_pct": avg_humidity, "live": live, "window": "9-11 PM tonight"},
        "aura_message": message,
    }