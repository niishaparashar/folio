"""Server-only transactional email transport. No code or provider details in logs."""
import json
import urllib.request
import urllib.error

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email


BREVO_ENDPOINT = "https://api.brevo.com/v3/smtp/email"


def email_otp_available():
    secret = getattr(settings, "FOLIO_EMAIL_OTP_SECRET", "")
    if (
        len(secret) < 32
        or secret in (settings.SECRET_KEY, settings.JWT_SIGNING_KEY)
        or any(label in secret.lower() for label in ("replace-me", "changeme", "django-insecure"))
        or not getattr(settings, "BREVO_API_KEY", "")
    ):
        return False
    try:
        validate_email(getattr(settings, "BREVO_SENDER_EMAIL", ""))
    except ValidationError:
        return False
    return True


class DeliveryError(Exception):
    pass


class NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    # Do not forward an API key to any redirected endpoint.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def message_payload(purpose, address, code):
    if purpose == "signup":
        subject = "Verify your Folio email address"
        text = (
            "Welcome to Folio!\n\n"
            f"Your email verification code is {code}.\n"
            "Enter it on the Folio registration screen to create your account. "
            "The code expires in 10 minutes.\n\n"
            "If you didn't request this, you can ignore this email."
        )
    elif purpose == "reset":
        subject = "Reset your Folio password"
        text = (
            f"Your Folio password reset code is {code}.\n\n"
            "Enter it on the Folio password reset screen. The code expires in 10 minutes. "
            "Do not share this code with anyone.\n\n"
            "If you didn't request a password reset, you can ignore this email."
        )
    else:
        raise ValueError("Unknown email OTP purpose")
    return {
        "sender": {
            "email": settings.BREVO_SENDER_EMAIL,
            "name": settings.BREVO_SENDER_NAME,
        },
        "to": [{"email": address}],
        "subject": subject,
        "textContent": text,
    }


def send_otp(purpose, address, code):
    if not email_otp_available():
        raise DeliveryError("Email delivery unavailable")
    request = urllib.request.Request(
        BREVO_ENDPOINT,
        data=json.dumps(message_payload(purpose, address, code)).encode("utf-8"),
        headers={
            "api-key": settings.BREVO_API_KEY,
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.build_opener(NoRedirectHandler()).open(request, timeout=4) as response:
            if response.status != 201:
                raise DeliveryError("Email delivery unavailable")
    except (urllib.error.URLError, OSError, ValueError):
        # Do not propagate a provider exception or body to the caller.
        raise DeliveryError("Email delivery unavailable") from None
