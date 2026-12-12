"""Settings. All secrets come from environment variables (see .env.example)."""
import os
from pathlib import Path
from urllib.parse import unquote, urlparse

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

ENV = os.getenv("TIG_ENV", "development")
IS_PROD = ENV == "production"
DEBUG = not IS_PROD

SECRET_KEY = os.getenv("SECRET_KEY", "")
if not SECRET_KEY:
    if IS_PROD:
        raise RuntimeError("SECRET_KEY must be set in production.")
    SECRET_KEY = "dev-only-insecure-key-change-me-dev-only-insecure-key"
if IS_PROD and len(SECRET_KEY) < 50:
    raise RuntimeError("SECRET_KEY must be at least 50 characters in production.")

APP_URL = os.getenv("APP_URL", "http://localhost:8000").rstrip("/")
TRUST_PROXY = os.getenv("TRUST_PROXY", "false").lower() == "true"
ALLOWED_HOSTS = [h.strip() for h in os.getenv("ALLOWED_HOSTS", "localhost,127.0.0.1,testserver").split(",") if h.strip()]
CSRF_TRUSTED_ORIGINS = [APP_URL]

# Vercel: its own address is allowed automatically, so a fresh deploy never shows "DisallowedHost".
ON_VERCEL = bool(os.getenv("VERCEL"))
if ON_VERCEL:
    for _h in (os.getenv("VERCEL_URL"), os.getenv("VERCEL_BRANCH_URL"), os.getenv("VERCEL_PROJECT_PRODUCTION_URL")):
        if _h and _h not in ALLOWED_HOSTS:
            ALLOWED_HOSTS.append(_h)
            CSRF_TRUSTED_ORIGINS.append("https://" + _h)
    if ".vercel.app" not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(".vercel.app")
    CSRF_TRUSTED_ORIGINS.append("https://*.vercel.app")
    TRUST_PROXY = True


def _db(url: str, name_fallback: str = "tigcrm") -> dict:
    u = urlparse(url)
    opts = {}
    if "sslmode=" in (u.query or ""):
        opts["sslmode"] = u.query.split("sslmode=")[1].split("&")[0]
    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": (u.path or "/").lstrip("/") or name_fallback,
        "USER": unquote(u.username or ""),
        "PASSWORD": unquote(u.password or ""),
        "HOST": u.hostname or "localhost",
        "PORT": str(u.port or 5432),
        "OPTIONS": opts,
        "CONN_MAX_AGE": 0,
        "DISABLE_SERVER_SIDE_CURSORS": True,  # also required behind pgbouncer-style poolers
    }


_app_url = os.getenv("DATABASE_URL", "postgresql://tig_app:tig_app_password@localhost:5432/tigcrm")
_owner_url = os.getenv("MIGRATION_DATABASE_URL", _app_url)
DATABASES = {
    "default": _db(_app_url),  # restricted role: row-level security applies
    "owner": _db(_owner_url),  # migrations, tenant creation, seeding
}

INSTALLED_APPS = ["django.contrib.staticfiles", "core", "accounts", "crm"]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "core.middleware.SecurityHeadersMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
]
ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [BASE_DIR / "templates"],
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": ["django.template.context_processors.request"]},
}]
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
USE_TZ = True
TIME_ZONE = "UTC"
LANGUAGE_CODE = "en"
USE_I18N = True

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
WHITENOISE_USE_FINDERS = ON_VERCEL  # serve /static straight from the source folder when no collectstatic ran
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

# Cookies / CSRF. The session cookie is set by accounts.http; CSRF cookie is readable by our JS (double submit).
CSRF_COOKIE_HTTPONLY = False
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SECURE = IS_PROD
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
X_FRAME_OPTIONS = "DENY"
if IS_PROD:
    SECURE_HSTS_SECONDS = 63072000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

LOGGING = {"version": 1, "disable_existing_loggers": False,
           "handlers": {"console": {"class": "logging.StreamHandler"}},
           "root": {"handlers": ["console"], "level": "INFO"}}

# ---- Phase 6-8 options (all optional; every feature degrades gracefully when unset) ----
EMAIL_HOST = os.getenv("EMAIL_HOST", "")                  # empty = mails stay "queued" in the outbox
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = os.getenv("EMAIL_USE_TLS", "true").lower() == "true"
DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL", "crm@localhost")
IMAP_HOST = os.getenv("IMAP_HOST", "")                    # for `python manage.py fetchmail`
IMAP_USER = os.getenv("IMAP_USER", "")
IMAP_PASSWORD = os.getenv("IMAP_PASSWORD", "")
IMAP_TENANT_SLUG = os.getenv("IMAP_TENANT_SLUG", "")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")    # AI assist uses Claude when set, a local summary otherwise
AI_MODEL = os.getenv("AI_MODEL", "claude-sonnet-4-5")
WEBHOOK_ALLOW_PRIVATE = os.getenv("WEBHOOK_ALLOW_PRIVATE", "false").lower() == "true"  # tests / on-prem only

# ---- Phase 10 hardening ----
DATA_UPLOAD_MAX_MEMORY_SIZE = 4 * 1024 * 1024  # largest body we read (CSV import is capped at 3 MB of text)
DATA_UPLOAD_MAX_NUMBER_FIELDS = 200
BACKUP_DIR = os.getenv("BACKUP_DIR", str(BASE_DIR / "backups"))
