import os
import secrets
import smtplib
from email.message import EmailMessage

from dotenv import load_dotenv

load_dotenv()


def make_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def send_code(to_email: str, code: str) -> None:
    user = os.getenv("SMTP_USER")
    password = os.getenv("SMTP_APP_PASSWORD", "").replace(" ", "")
    if not user or not password:
        raise RuntimeError("SMTP settings are missing in .env")
    msg = EmailMessage()
    msg["Subject"] = "Your AURA verification code"
    msg["From"] = user
    msg["To"] = to_email
    msg.set_content(
        f"Your AURA code is {code}. It expires in 10 minutes. "
        "If this was not you, ignore this email."
    )
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=15) as server:
        server.login(user, password)
        server.send_message(msg)