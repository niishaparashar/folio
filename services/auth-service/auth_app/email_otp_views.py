"""Separate signup and reset codes with transactional persistence and rate control."""
import hashlib
import hmac
import logging
import math
import secrets
import time
import uuid
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from .models import EmailOTPChallenge, EmailOTPRate, User
from .otp_delivery import DeliveryError, email_otp_available, send_otp
from .serializers import RegisterSerializer, UserSerializer


LOG = logging.getLogger(__name__)
CODE_TTL = timedelta(minutes=10)
MAX_ATTEMPTS = 5
RESEND_SECONDS = 60
INVALID_CODE = {"error": "Invalid or expired code. Check the code or request a new one."}
UNAVAILABLE = {"error": "Email verification is not configured. Please try again later."}


class EmailInput(serializers.Serializer):
    email = serializers.EmailField(max_length=254)


class CodeInput(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    challenge_id = serializers.UUIDField()
    code = serializers.RegexField(r"\A[0-9]{6}\Z", max_length=6, trim_whitespace=False)


class ResetInput(CodeInput):
    password = serializers.CharField(
        write_only=True, min_length=8, max_length=128, trim_whitespace=False
    )


def digest(*parts):
    message = "\x00".join(str(part) for part in parts).encode("utf-8")
    return hmac.new(settings.FOLIO_EMAIL_OTP_SECRET.encode("utf-8"), message, hashlib.sha256).hexdigest()


def email_key(email):
    return digest("email", email.lower())


def client_key(request):
    # DRF respects configured trusted-proxy count. The gateway overwrites the
    # forwarding header; raw arbitrary client-provided email/IP values aren't stored.
    return digest("ip", _ClientIdent().get_ident(request))


class _ClientIdent(SimpleRateThrottle):
    rate = "1/minute"  # only used to obtain the normalized client identity

    def get_cache_key(self, request, view):
        return None


def reserve_rates(specs, now):
    """Called within transaction.atomic. Persistent row locks serialize all workers.

    Each spec is (key, fixed-window seconds, max accepted requests, cooldown seconds).
    Return a Retry-After value without incrementing any bucket on rejected requests.
    """
    locked = []
    retry_after = 0
    for key, window, maximum, cooldown in sorted(specs):
        row, _ = EmailOTPRate.objects.select_for_update().get_or_create(
            key=key, defaults={"started_at": now}
        )
        elapsed = (now - row.started_at).total_seconds()
        if elapsed >= window:
            row.started_at = now
            row.count = 0
            elapsed = 0
        if row.count >= maximum:
            retry_after = max(retry_after, math.ceil(window - elapsed))
        if row.last_at is not None and cooldown:
            since = (now - row.last_at).total_seconds()
            if since < cooldown:
                retry_after = max(retry_after, math.ceil(cooldown - since))
        locked.append(row)
    if retry_after:
        return retry_after
    for row in locked:
        row.count += 1
        row.last_at = now
        row.save(update_fields=["started_at", "count", "last_at"])
    return 0


def rate_limited(wait):
    return Response(
        {"error": "Too many requests. Please wait before trying again.", "retry_after": wait},
        status=429,
        headers={"Retry-After": str(wait)},
    )


def request_limits(request, purpose, key):
    return [
        (digest("rate", purpose, "send-ip", client_key(request)), 3600, 20, 0),
        (digest("rate", purpose, "send-email", key), 3600, 3, RESEND_SECONDS),
    ]


def verify_limit(request, purpose):
    return [(digest("rate", purpose, "verify-ip", client_key(request)), 60, 30, 0)]


def prune_stale(now):
    # Bounded opportunistic cleanup. Never delete an active bucket/challenge.
    if secrets.randbelow(32):
        return
    cutoff = now - timedelta(days=2)
    stale_challenges = list(
        EmailOTPChallenge.objects.filter(expires_at__lt=cutoff).values_list("pk", flat=True)[:100]
    )
    stale_rates = list(
        EmailOTPRate.objects.filter(started_at__lt=cutoff).values_list("pk", flat=True)[:100]
    )
    EmailOTPChallenge.objects.filter(pk__in=stale_challenges, expires_at__lt=cutoff).delete()
    EmailOTPRate.objects.filter(pk__in=stale_rates, started_at__lt=cutoff).delete()


def masked_response_delay(started):
    # Same response shape and a common minimum response time regardless of
    # account existence. Provider/network delays beyond the floor may vary.
    remaining = 4.5 - (time.monotonic() - started)
    if remaining > 0:
        time.sleep(remaining)


def issue_code(request, purpose):
    if not email_otp_available():
        return Response(UNAVAILABLE, status=503)
    serializer = EmailInput(data=request.data)
    serializer.is_valid(raise_exception=True)
    email = serializer.validated_data["email"].lower()
    key = email_key(email)
    now = timezone.now()
    started = time.monotonic()
    with transaction.atomic():
        wait = reserve_rates(request_limits(request, purpose, key), now)
        if wait:
            return rate_limited(wait)
        # Case-ambiguous legacy account addresses are not eligible for OTP.
        matches = list(
            User.objects.filter(email__iexact=email).order_by("pk")[:2]
        )
        target = matches[0] if purpose == "reset" and len(matches) == 1 else None
        if target is not None and (not target.is_active or not target.has_usable_password()):
            target = None
        eligible = not matches if purpose == "signup" else target is not None

        # One outstanding code per email and purpose. The email-rate row lock
        # serializes concurrent issuance; the challenge lock serializes use.
        EmailOTPChallenge.objects.filter(
            purpose=purpose, email_digest=key, consumed_at__isnull=True
        ).update(consumed_at=now)
        challenge_id = uuid.uuid4()
        code = f"{secrets.randbelow(1_000_000):06d}"
        EmailOTPChallenge.objects.create(
            id=challenge_id, purpose=purpose, email_digest=key,
            code_digest=digest("code", purpose, challenge_id, key, code),
            user=target, eligible=eligible, expires_at=now + CODE_TTL,
            attempts_remaining=MAX_ATTEMPTS,
        )
    # Dummy challenges have identical response shape but don't send unwanted mail.
    if eligible:
        try:
            send_otp(purpose, email, code)
        except DeliveryError:
            # No provider response, recipient, API key, or OTP in application logs.
            LOG.warning("Email OTP delivery failed")
            EmailOTPChallenge.objects.filter(pk=challenge_id, consumed_at__isnull=True).update(
                consumed_at=timezone.now()
            )
    masked_response_delay(started)
    prune_stale(now)
    return Response({
        "message": (
            "If this address is eligible, a verification code has been sent."
            if purpose == "signup"
            else "If an eligible account exists, a password reset code has been sent."
        ),
        "challenge_id": str(challenge_id), "expires_in": int(CODE_TTL.total_seconds()),
        "resend_after": RESEND_SECONDS,
    }, status=202)


def verified_challenge(request, data, purpose):
    """Verify while locked. Caller owns transaction; return (challenge, response)."""
    now = timezone.now()
    wait = reserve_rates(verify_limit(request, purpose), now)
    if wait:
        return None, rate_limited(wait)
    key = email_key(data["email"])
    challenge = EmailOTPChallenge.objects.select_for_update().filter(
        id=data["challenge_id"], purpose=purpose, email_digest=key,
    ).first()
    now = timezone.now()
    if (
        challenge is None or challenge.consumed_at is not None
        or challenge.expires_at <= now or challenge.attempts_remaining == 0
    ):
        return None, Response(INVALID_CODE, status=400)
    candidate = digest("code", purpose, challenge.id, key, data["code"])
    matches = hmac.compare_digest(challenge.code_digest, candidate)
    if not matches or not challenge.eligible:
        challenge.attempts_remaining -= 1
        if challenge.attempts_remaining == 0:
            challenge.consumed_at = now
        challenge.save(update_fields=["attempts_remaining", "consumed_at"])
        return None, Response(INVALID_CODE, status=400)
    return challenge, None


def register_verified(request):
    """Called by the existing register route when verification is required."""
    if not email_otp_available():
        return Response(UNAVAILABLE, status=503)
    proof = CodeInput(data=request.data)
    if not proof.is_valid():
        return Response(
            {"error": "Enter your email verification code before creating an account."}, status=400
        )
    with transaction.atomic():
        challenge, failure = verified_challenge(request, proof.validated_data, "signup")
        if failure is not None:
            return failure
        # Do not validate account identity/username until the email proof succeeds.
        serializer = RegisterSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=400)
        user = serializer.save()
        challenge.consumed_at = timezone.now()
        challenge.save(update_fields=["consumed_at"])
        return Response({"message": "User registered successfully", "user": UserSerializer(user).data},
                        status=201)


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def email_otp_config(request):
    return Response({
        "registration_required": settings.FOLIO_REQUIRE_EMAIL_VERIFICATION,
        "available": email_otp_available(),
    })


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
def request_signup_otp(request):
    return issue_code(request, "signup")


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
def request_reset_otp(request):
    return issue_code(request, "reset")


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
def complete_password_reset(request):
    if not email_otp_available():
        return Response(UNAVAILABLE, status=503)
    serializer = ResetInput(data=request.data)
    serializer.is_valid(raise_exception=True)
    with transaction.atomic():
        challenge, failure = verified_challenge(request, serializer.validated_data, "reset")
        if failure is not None:
            return failure
        user = User.objects.select_for_update().filter(pk=challenge.user_id, is_active=True).first()
        if (user is None or not user.has_usable_password() or email_key(user.email) != challenge.email_digest
                or challenge.expires_at <= timezone.now()):
            challenge.consumed_at = timezone.now()
            challenge.save(update_fields=["consumed_at"])
            return Response(INVALID_CODE, status=400)
        password = serializer.validated_data["password"]
        try:
            validate_password(password, user=user)
        except DjangoValidationError as exc:
            return Response({"password": exc.messages}, status=400)
        user.set_password(password)
        user.save(update_fields=["password"])
        # Lock the user before revoking refresh tokens. Refresh rotation and
        # password sign-in also lock the user before minting/authenticating.
        now = timezone.now()
        # Same row-lock ordering as refresh/logout, then blacklist. Logout may
        # concurrently revoke a token; locking first avoids constraint races.
        outstanding = list(OutstandingToken.objects.select_for_update().filter(
            user=user, expires_at__gt=now
        ).order_by("pk").values_list("pk", flat=True))
        BlacklistedToken.objects.bulk_create(
            [BlacklistedToken(token_id=pk) for pk in outstanding], ignore_conflicts=True
        )
        challenge.consumed_at = now
        challenge.save(update_fields=["consumed_at"])
    return Response({"message": "Password reset successfully. Sign in with your new password."})
