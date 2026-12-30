"""Environment-driven Django configuration.

The Compose stack exposes only a loopback gateway. Public deployment must
configure TLS, explicit hosts, and independent random secrets.
"""
import os
from pathlib import Path
from datetime import timedelta

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

load_dotenv()
BASE_DIR = Path(__file__).resolve().parent.parent


def enabled(name, default=False):
    return os.getenv(name, str(default)).lower() in ("1", "true", "yes")


def items(name, default=""):
    return [value.strip() for value in os.getenv(name, default).split(",") if value.strip()]


def secret(name, minimum, fallback=None):
    value = os.getenv(name) or fallback
    if not value or len(value) < minimum or any(
        label in value.lower() for label in ("django-insecure", "replace-me", "changeme")
    ):
        raise ImproperlyConfigured(f"{name} must contain a strong random secret ({minimum}+ characters)")
    return value


DEBUG = enabled("DEBUG")
SECRET_KEY = secret("SECRET_KEY", 32 if DEBUG else 50)
JWT_SIGNING_KEY = secret("JWT_SIGNING_KEY", 32, SECRET_KEY if DEBUG else None)
if not DEBUG and SECRET_KEY == JWT_SIGNING_KEY:
    raise ImproperlyConfigured("SECRET_KEY and JWT_SIGNING_KEY must be different")
ALLOWED_HOSTS = items("ALLOWED_HOSTS", "localhost,127.0.0.1")
if "*" in ALLOWED_HOSTS:
    raise ImproperlyConfigured("ALLOWED_HOSTS must list specific host names")
CORS_ALLOWED_ORIGINS = items("CORS_ALLOWED_ORIGINS")
CSRF_TRUSTED_ORIGINS = items("CSRF_TRUSTED_ORIGINS")
SECURE_TRANSPORT = enabled("FOLIO_SECURE_TRANSPORT", not DEBUG)
SECURE_SSL_REDIRECT = SECURE_TRANSPORT
# Internal readiness checks use plain HTTP on the private service network.
SECURE_REDIRECT_EXEMPT = [r"^healthz/$"]
SESSION_COOKIE_SECURE = SECURE_TRANSPORT
CSRF_COOKIE_SECURE = SECURE_TRANSPORT
SECURE_HSTS_SECONDS = 31536000 if SECURE_TRANSPORT else 0
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
if enabled("TRUST_PROXY"):
    # Only enable behind a trusted proxy that overwrites X-Forwarded-Proto.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

INSTALLED_APPS = [
    "django.contrib.admin", "django.contrib.auth", "django.contrib.contenttypes",
    "django.contrib.sessions", "django.contrib.messages", "django.contrib.staticfiles",
    "rest_framework", "corsheaders", "auth_app",
    "rest_framework_simplejwt.token_blacklist",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "core.urls"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [], "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
    ]},
}]
WSGI_APPLICATION = "core.wsgi.application"
DATABASES = {"default": {
    "ENGINE": "django.db.backends.postgresql",
    "NAME": os.getenv("DB_NAME", "foliodb"),
    "USER": os.getenv("DB_USER", "foliouser"),
    "PASSWORD": os.getenv("DB_PASSWORD", ""),
    "HOST": os.getenv("DB_HOST", "localhost"),
    "PORT": os.getenv("DB_PORT", "5432"),
    "CONN_MAX_AGE": 60,
    "CONN_HEALTH_CHECKS": True,
}}
if enabled("FOLIO_TEST_SQLITE"):
    if not DEBUG:
        raise ImproperlyConfigured("FOLIO_TEST_SQLITE requires DEBUG=True")
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}

CACHE_URL = os.getenv("CACHE_URL")
CACHES = {"default": {
    "BACKEND": "django.core.cache.backends.redis.RedisCache",
    "LOCATION": CACHE_URL,
    "KEY_PREFIX": "auth-service",
} if CACHE_URL else {
    "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
    "LOCATION": "auth-service",
}}
LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
DATA_UPLOAD_MAX_MEMORY_SIZE = 1_048_576
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": ("rest_framework.permissions.IsAuthenticated",),
    "DEFAULT_THROTTLE_CLASSES": (
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ),
    "DEFAULT_THROTTLE_RATES": {"anon": "120/min", "user": "240/min"},
    "NUM_PROXIES": int(os.getenv("FOLIO_NUM_PROXIES", "0")),
    "DEFAULT_RENDERER_CLASSES": ("rest_framework.renderers.JSONRenderer",),
}
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "SIGNING_KEY": JWT_SIGNING_KEY,
    "ALGORITHM": "HS256",
    "ISSUER": "folio",
    "AUDIENCE": "folio-api",
    "AUTH_HEADER_TYPES": ("Bearer",),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
}
AUTH_USER_MODEL = "auth_app.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]


# Registration verification is required by default, including local Compose.
# Only explicitly opted-out disposable loopback tests may register without it.
BREVO_API_KEY = os.getenv("BREVO_API_KEY", "").strip()
BREVO_SENDER_EMAIL = os.getenv("BREVO_SENDER_EMAIL", "").strip()
BREVO_SENDER_NAME = os.getenv("BREVO_SENDER_NAME", "Folio").strip() or "Folio"
FOLIO_EMAIL_OTP_SECRET = os.getenv("FOLIO_EMAIL_OTP_SECRET", "")
FOLIO_REQUIRE_EMAIL_VERIFICATION = (
    SECURE_TRANSPORT or bool(BREVO_API_KEY or BREVO_SENDER_EMAIL)
    or enabled("FOLIO_REQUIRE_EMAIL_VERIFICATION", True)
)
