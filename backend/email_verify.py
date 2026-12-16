import os
import secrets
import smtplib
from email.message import EmailMessage

import httpx
from dotenv import load_dotenv

load_dotenv()


def make_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def send_code(to_email: str, code: str) -> None:
    resend_api_key = os.getenv("RESEND_API_KEY")
    if resend_api_key:
        sender = os.getenv("EMAIL_FROM")
        if not sender:
            raise RuntimeError("EMAIL_FROM is required when RESEND_API_KEY is configured")
        try:
            response = httpx.post(
                "https://api.resend.com/emails",
                headers={"Authorization": f"Bearer {resend_api_key}"},
                json={
                    "from": sender,
                    "to": [to_email],
                    "subject": "Your AURA verification code",
                    "text": (
                        f"Your AURA code is {code}. It expires in 10 minutes. "
                        "If this was not you, ignore this email."
                    ),
                },
                timeout=15,
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise RuntimeError("Verification email provider request failed") from exc
        return

    user = os.getenv("SMTP_USER")
    password = os.getenv("SMTP_APP_PASSWORD", "").replace(" ", "")
    if not user or not password:
        raise RuntimeError("Configure RESEND_API_KEY and EMAIL_FROM, or Gmail SMTP settings")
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