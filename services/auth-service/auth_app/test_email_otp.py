from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest.mock import patch

from django.core.cache import cache
from django.db import close_old_connections, connection, connections
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from .models import EmailOTPChallenge, EmailOTPRate, User
from .otp_delivery import message_payload


OTP_SETTINGS = dict(
    ALLOWED_HOSTS=["testserver"], SECURE_SSL_REDIRECT=False,
    FOLIO_REQUIRE_EMAIL_VERIFICATION=True,
    FOLIO_EMAIL_OTP_SECRET="test-otp-dedicated-secret-" + "Q" * 48,
    BREVO_API_KEY="disposable-test-key-never-sent",
    BREVO_SENDER_EMAIL="sender@example.test",
    BREVO_SENDER_NAME="Folio",
)
BASE = "/api/auth/email-otp/"
REGISTER = "/api/auth/register/"
LOGIN = "/api/auth/login/"
RESET_COMPLETE = BASE + "reset/complete/"
OLD_PASSWORD = "Folio-OldPassword!-J93K"
NEW_PASSWORD = "Folio-ChangedPassword!-G73B"


@override_settings(**OTP_SETTINGS)
class EmailOTPTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.owner = User.objects.create_user("owner@example.test", "owner", OLD_PASSWORD)
        delivery = patch("auth_app.email_otp_views.send_otp")
        delay = patch("auth_app.email_otp_views.masked_response_delay")
        self.delivery = delivery.start()
        self.addCleanup(delivery.stop)
        delay.start()
        self.addCleanup(delay.stop)

    def request(self, purpose, email):
        response = self.client.post(BASE + purpose + "/request/", {"email": email}, format="json")
        self.assertEqual(response.status_code, 202, response.data)
        self.assertNotIn("code", response.data)
        self.assertIn("challenge_id", response.data)
        return response.data

    def proof(self, purpose, email):
        data = self.request(purpose, email)
        args = self.delivery.call_args.args
        self.assertEqual(args[:2], (purpose, email.lower()))
        self.assertRegex(args[2], r"^[0-9]{6}$")
        challenge = EmailOTPChallenge.objects.get(pk=data["challenge_id"])
        self.assertNotEqual(challenge.code_digest, args[2])
        self.assertNotEqual(challenge.email_digest, email)
        return {"email": email, "challenge_id": data["challenge_id"], "code": args[2]}

    def test_signup_requires_verified_email_and_code_is_single_use(self):
        payload = {"email": "new@example.test", "username": "new.user", "password": NEW_PASSWORD}
        response = self.client.post(REGISTER, payload, format="json")
        self.assertEqual(response.status_code, 400)
        proof = self.proof("signup", payload["email"])
        self.assertFalse(User.objects.filter(email=payload["email"]).exists())
        response = self.client.post(REGISTER, {**payload, **proof}, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        user = User.objects.get(email=payload["email"])
        self.assertTrue(user.check_password(NEW_PASSWORD))
        self.assertIsNotNone(EmailOTPChallenge.objects.get(pk=proof["challenge_id"]).consumed_at)
        self.assertEqual(self.client.post(REGISTER, {**payload, **proof}, format="json").status_code, 400)
        # Normal login remains password-only, including for old accounts.
        for email, password in [(payload["email"], NEW_PASSWORD), (self.owner.email, OLD_PASSWORD)]:
            self.assertEqual(self.client.post(LOGIN, {"email": email, "password": password}, format="json").status_code, 200)

    def test_signup_code_bound_to_email_and_never_usable_for_reset(self):
        proof = self.proof("signup", "new@example.test")
        result = self.client.post(REGISTER, {**proof, "email": "different@example.test",
                                            "username": "other", "password": NEW_PASSWORD}, format="json")
        self.assertEqual(result.status_code, 400)
        result = self.client.post(RESET_COMPLETE, {**proof, "password": NEW_PASSWORD}, format="json")
        self.assertEqual(result.status_code, 400)
        self.assertFalse(User.objects.filter(username="other").exists())

    def test_dummy_reset_response_and_legacy_account_login(self):
        absent = self.request("reset", "absent@example.test")
        self.delivery.assert_not_called()
        real = self.request("reset", self.owner.email)
        self.assertEqual(set(absent), set(real))
        self.assertEqual(absent["message"], real["message"])
        self.assertEqual(absent["expires_in"], real["expires_in"])
        self.assertEqual(absent["resend_after"], real["resend_after"])
        result = self.client.post(RESET_COMPLETE, {
            "email": "absent@example.test", "challenge_id": absent["challenge_id"],
            "code": "000001", "password": NEW_PASSWORD,
        }, format="json")
        self.assertEqual(result.status_code, 400)
        self.assertEqual(self.client.post(LOGIN, {"email": self.owner.email, "password": OLD_PASSWORD}, format="json").status_code, 200)

    def test_reset_validates_password_revokes_refresh_and_prevents_replay(self):
        tokens = self.client.post(LOGIN, {"email": self.owner.email, "password": OLD_PASSWORD}, format="json").data["tokens"]
        proof = self.proof("reset", self.owner.email)
        weak = self.client.post(RESET_COMPLETE, {**proof, "password": "12345678"}, format="json")
        self.assertEqual(weak.status_code, 400)
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.check_password(OLD_PASSWORD))
        result = self.client.post(RESET_COMPLETE, {**proof, "password": NEW_PASSWORD}, format="json")
        self.assertEqual(result.status_code, 200, result.data)
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.check_password(NEW_PASSWORD))
        self.assertEqual(self.owner.pk, User.objects.get(email=self.owner.email).pk)
        self.assertEqual(self.client.post(RESET_COMPLETE, {**proof, "password": OLD_PASSWORD}, format="json").status_code, 400)
        refresh = self.client.post("/api/auth/token/refresh/", {"refresh": tokens["refresh"]}, format="json")
        self.assertEqual(refresh.status_code, 401)
        self.assertEqual(self.client.post(LOGIN, {"email": self.owner.email, "password": OLD_PASSWORD}, format="json").status_code, 400)
        self.assertEqual(self.client.post(LOGIN, {"email": self.owner.email, "password": NEW_PASSWORD}, format="json").status_code, 200)

    def test_expiry_attempt_limit_and_resend(self):
        proof = self.proof("reset", self.owner.email)
        wrong = "000000" if proof["code"] != "000000" else "000001"
        for _ in range(5):
            response = self.client.post(RESET_COMPLETE, {**proof, "code": wrong, "password": NEW_PASSWORD}, format="json")
            self.assertEqual(response.status_code, 400)
        self.assertEqual(self.client.post(RESET_COMPLETE, {**proof, "password": NEW_PASSWORD}, format="json").status_code, 400)
        self.assertEqual(self.client.post(BASE + "reset/request/", {"email": self.owner.email}, format="json").status_code, 429)
        EmailOTPRate.objects.update(last_at=timezone.now() - timedelta(seconds=61))
        next_proof = self.proof("reset", self.owner.email)
        self.assertNotEqual(next_proof["challenge_id"], proof["challenge_id"])
        EmailOTPChallenge.objects.filter(pk=next_proof["challenge_id"]).update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.client.post(RESET_COMPLETE, {**next_proof, "password": NEW_PASSWORD}, format="json").status_code, 400)
        EmailOTPRate.objects.update(last_at=timezone.now() - timedelta(seconds=61))
        self.proof("reset", self.owner.email)
        EmailOTPRate.objects.update(last_at=timezone.now() - timedelta(seconds=61))
        self.assertEqual(self.client.post(BASE + "reset/request/", {"email": self.owner.email}, format="json").status_code, 429)

    def test_signup_and_reset_emails_are_distinct(self):
        signup = message_payload("signup", "sample@example.test", "123456")
        reset = message_payload("reset", "sample@example.test", "654321")
        self.assertNotEqual(signup["subject"], reset["subject"])
        self.assertIn("123456", signup["textContent"])
        self.assertIn("654321", reset["textContent"])
        self.assertEqual(signup["to"], [{"email": "sample@example.test"}])
        self.assertEqual(reset["to"], signup["to"])

    def test_unknown_email_and_oauth_only_account_are_ineligible_for_reset(self):
        User.objects.create_user("oauth@example.test", "oauth", None)
        self.request("reset", "oauth@example.test")
        self.delivery.assert_not_called()
        self.request("signup", self.owner.email)
        self.delivery.assert_not_called()

    @override_settings(BREVO_API_KEY="")
    def test_unconfigured_verification_fails_closed_but_old_login_works(self):
        config = self.client.get(BASE + "config/")
        self.assertEqual(config.data, {"registration_required": True, "available": False})
        response = self.client.post(REGISTER, {"email": "new@example.test", "username": "new",
                                               "password": NEW_PASSWORD}, format="json")
        self.assertEqual(response.status_code, 503)
        self.assertFalse(User.objects.filter(email="new@example.test").exists())
        self.assertEqual(self.client.post(BASE + "reset/request/", {"email": self.owner.email}, format="json").status_code, 503)
        self.assertEqual(self.client.post(LOGIN, {"email": self.owner.email, "password": OLD_PASSWORD}, format="json").status_code, 200)


@override_settings(**OTP_SETTINGS)
class EmailOTPConcurrencyTests(TransactionTestCase):
    def setUp(self):
        cache.clear()
        User.objects.create_user("owner@example.test", "owner", OLD_PASSWORD)

    def run_concurrently(self, operation):
        def worker():
            try:
                close_old_connections()
                return operation(APIClient())
            finally:
                # Worker-local persistent connections must actually close before Django drops the disposable DB.
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            return list(pool.map(lambda _: worker(), range(2)))

    def test_concurrent_requests_share_cooldown(self):
        if connection.vendor != "postgresql":
            self.skipTest("PostgreSQL row locking required")
        with patch("auth_app.email_otp_views.send_otp") as delivery, patch("auth_app.email_otp_views.masked_response_delay"):
            result = self.run_concurrently(lambda client: client.post(
                BASE + "reset/request/", {"email": "owner@example.test"}, format="json").status_code)
            self.assertCountEqual(result, [202, 429])
            self.assertEqual(delivery.call_count, 1)

    def test_concurrent_completion_is_single_use(self):
        if connection.vendor != "postgresql":
            self.skipTest("PostgreSQL row locking required")
        with patch("auth_app.email_otp_views.send_otp") as delivery, patch("auth_app.email_otp_views.masked_response_delay"):
            response = APIClient().post(BASE + "reset/request/", {"email": "owner@example.test"}, format="json")
            self.assertEqual(response.status_code, 202)
            payload = {"email": "owner@example.test", "challenge_id": response.data["challenge_id"],
                       "code": delivery.call_args.args[2], "password": NEW_PASSWORD}
        result = self.run_concurrently(lambda client: client.post(RESET_COMPLETE, payload, format="json").status_code)
        self.assertCountEqual(result, [200, 400])
