import pytest

import email_verify


def test_send_code_uses_resend_api(monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "test-api-key")
    monkeypatch.setenv("EMAIL_FROM", "AURA <verify@example.com>")
    requests = []

    class Response:
        def raise_for_status(self):
            pass

    def post(url, **kwargs):
        requests.append((url, kwargs))
        return Response()

    monkeypatch.setattr(email_verify.httpx, "post", post)

    email_verify.send_code("user@example.com", "123456")

    assert requests == [
        (
            "https://api.resend.com/emails",
            {
                "headers": {"Authorization": "Bearer test-api-key"},
                "json": {
                    "from": "AURA <verify@example.com>",
                    "to": ["user@example.com"],
                    "subject": "Your AURA verification code",
                    "text": (
                        "Your AURA code is 123456. It expires in 10 minutes. "
                        "If this was not you, ignore this email."
                    ),
                },
                "timeout": 15,
            },
        )
    ]


def test_send_code_requires_sender_for_resend(monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "test-api-key")
    monkeypatch.delenv("EMAIL_FROM", raising=False)

    with pytest.raises(RuntimeError, match="EMAIL_FROM is required"):
        email_verify.send_code("user@example.com", "123456")
