"""Local management commands use SQLite. Production requires explicit configuration.

MIZAN_ENV=demo is the public walkthrough: fictional data, no passwords, and a database
and keys that live only as long as the server process.
"""
import os
from pathlib import Path
from secrets import token_hex, token_urlsafe
from tempfile import gettempdir

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent
ENV = os.environ.get("MIZAN_ENV", "development")
if ENV not in {"production", "development", "demo"}:
    raise ImproperlyConfigured("MIZAN_ENV must be development, demo or production")
PRODUCTION = ENV == "production"
DEMO = ENV == "demo"


def required(name):
    value = os.environ.get(name, "")
    if not value.strip():
        raise ImproperlyConfigured(f"Set {name}")
    return value


def local_secret():
    path = BASE_DIR / ".mizan-dev-key"
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        return path.read_text(encoding="ascii").strip()
    with os.fdopen(fd, "w", encoding="ascii") as f:
        key = token_urlsafe(64)
        f.write(key)
    return key


DEBUG = os.environ.get("MIZAN_DEBUG") == "1"
if PRODUCTION:
    if DEBUG:
        raise ImproperlyConfigured("Disable debugging in production")
    SECRET_KEY = required("MIZAN_SECRET_KEY")
    if len(SECRET_KEY) < 50 or len(set(SECRET_KEY)) < 12 or SECRET_KEY.startswith("django-insecure-"):
        raise ImproperlyConfigured("Use a dedicated random MIZAN_SECRET_KEY of at least 50 characters")
    MIZAN_AUDIT_KEY = required("MIZAN_AUDIT_KEY")
    if MIZAN_AUDIT_KEY == SECRET_KEY or len(MIZAN_AUDIT_KEY) < 50 or len(set(MIZAN_AUDIT_KEY)) < 12:
        raise ImproperlyConfigured("Use a separate random MIZAN_AUDIT_KEY of at least 50 characters")
    ALLOWED_HOSTS = [h.strip() for h in required("MIZAN_ALLOWED_HOSTS").split(",")]
    if any(not h or "*" in h or h.startswith(".") or "/" in h for h in ALLOWED_HOSTS):
        raise ImproperlyConfigured("Specify exact host names without schemes or wildcards")
elif DEMO:
    DEBUG = False
    # Every copy of the server must agree on these. They guard only made-up data: passwords are
    # off, and a session is a random row in a file that only its visitor's cookie names.
    SECRET_KEY, MIZAN_AUDIT_KEY = (
        f"public-demo-{use}-{os.environ.get('VERCEL_DEPLOYMENT_ID') or token_urlsafe(32)}" for use in ("web", "audit")
    )
    ALLOWED_HOSTS = ["127.0.0.1", "localhost", *filter(None, (
        os.environ.get(name) for name in ("VERCEL_URL", "VERCEL_BRANCH_URL", "VERCEL_PROJECT_PRODUCTION_URL")
    ))]
else:
    SECRET_KEY = os.environ.get("MIZAN_SECRET_KEY") or local_secret()
    MIZAN_AUDIT_KEY = os.environ.get("MIZAN_AUDIT_KEY") or SECRET_KEY
    ALLOWED_HOSTS = ["127.0.0.1", "localhost", "[::1]"]

if DEMO:
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": Path(gettempdir()) / f"mizan-demo-{token_hex(8)}.sqlite3",
        "OPTIONS": {"timeout": 15, "transaction_mode": "IMMEDIATE"},
    }}
elif PRODUCTION or os.environ.get("MIZAN_USE_POSTGRES") == "1":
    ssl_mode = os.environ.get("POSTGRES_SSLMODE", "require")
    if ssl_mode not in {"require", "verify-ca", "verify-full"} and not (
        ssl_mode == "disable" and required("POSTGRES_HOST") in {"127.0.0.1", "::1", "localhost", "db"}
    ):
        raise ImproperlyConfigured("Use TLS to reach remote PostgreSQL")
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": required("POSTGRES_DB"),
        "USER": required("POSTGRES_USER"),
        "PASSWORD": required("POSTGRES_PASSWORD"),
        "HOST": required("POSTGRES_HOST"),
        "PORT": os.environ.get("POSTGRES_PORT", "5432"),
        "CONN_MAX_AGE": 60,
        "CONN_HEALTH_CHECKS": True,
        "OPTIONS": {
            "connect_timeout": 5,
            "sslmode": ssl_mode,
        },
    }}
else:
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": os.environ.get("MIZAN_SQLITE_PATH") or BASE_DIR / "db.sqlite3",
        "OPTIONS": {"timeout": 15, "transaction_mode": "IMMEDIATE"},
    }}

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "accounts",
    "ledger",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "accounts.middleware.SecurityHeaders",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "accounts.middleware.Workspace",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [BASE_DIR / "templates"],
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
        "accounts.demo.context",
    ]},
}]
LANGUAGE_CODE = "ar"
LANGUAGES = [("ar", "العربية"), ("en", "English")]
LANGUAGE_COOKIE_NAME = "lang"
TIME_ZONE = "Asia/Riyadh"
USE_TZ = True
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
WHITENOISE_AUTOREFRESH = not PRODUCTION
WHITENOISE_USE_FINDERS = not PRODUCTION
WHITENOISE_MAX_AGE = 60 if PRODUCTION else 0
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 14}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
LOGIN_URL = "/login/"
SESSION_COOKIE_AGE = 8 * 60 * 60
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_COOKIE_HTTPONLY = CSRF_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = CSRF_COOKIE_SAMESITE = "Lax"
ON_VERCEL = DEMO and os.environ.get("VERCEL") == "1"
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = PRODUCTION or ON_VERCEL
SECURE_SSL_REDIRECT = PRODUCTION
SECURE_HSTS_SECONDS = 31536000 if PRODUCTION else 0
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
TRUST_PROXY = ON_VERCEL or (PRODUCTION and os.environ.get("MIZAN_TRUST_PROXY") == "1")
if TRUST_PROXY:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

DATA_UPLOAD_MAX_MEMORY_SIZE = 512 * 1024
DATA_UPLOAD_MAX_NUMBER_FILES = 1
DATA_UPLOAD_MAX_NUMBER_FIELDS = 140
FILE_UPLOAD_MAX_MEMORY_SIZE = 1024 * 1024
if PRODUCTION or DEMO:
    # Django request warnings may contain user-provided path or header fragments.
    LOGGING = {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {"minimal": {"()": "config.log.StatusOnly"}},
        "handlers": {"stderr": {"class": "logging.StreamHandler", "formatter": "minimal"}},
        "loggers": {
            name: {"handlers": ["stderr"], "level": "WARNING", "propagate": False}
            for name in ("django.request", "django.security")
        },
    }
