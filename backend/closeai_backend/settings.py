import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

_VALID_LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}


def _parse_bool_env(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    normalized = raw.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    return default


def _parse_int_env(name: str, default: int, *, minimum: int = 1) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError:
        return default
    return value if value >= minimum else default


def _parse_csv_env(name: str, default: list[str]) -> list[str]:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return list(default)
    items = [item.strip() for item in raw.split(",") if item.strip()]
    return items or list(default)


SECRET_KEY = os.environ.get(
    "DJANGO_SECRET_KEY",
    "django-insecure-closeai-dev-key-change-in-production",
)

DEBUG = _parse_bool_env("DJANGO_DEBUG", True)

ALLOWED_HOSTS = _parse_csv_env(
    "DJANGO_ALLOWED_HOSTS",
    ["*"] if DEBUG else ["localhost", "127.0.0.1"],
)

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "proposals",
]

MIDDLEWARE = [
    "closeai_backend.middleware.SimpleCorsMiddleware",
    "closeai_backend.middleware.SecurityHeadersMiddleware",
    "closeai_backend.middleware.SlidingWindowRateLimitMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "closeai_backend.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "closeai_backend.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": os.environ.get("CACHE_LOCATION", "closeai-default-cache"),
        "TIMEOUT": _parse_int_env("CACHE_DEFAULT_TIMEOUT", 300, minimum=1),
        "OPTIONS": {
            "MAX_ENTRIES": _parse_int_env("CACHE_MAX_ENTRIES", 5000, minimum=100),
        },
    }
}

CORS_ALLOWED_ORIGINS = _parse_csv_env(
    "CORS_ALLOWED_ORIGINS",
    ["http://localhost:4200", "http://127.0.0.1:4200"],
)
CORS_ALLOW_ALL_ORIGINS = _parse_bool_env("CORS_ALLOW_ALL_ORIGINS", DEBUG)

RATE_LIMIT_ENABLED = _parse_bool_env("RATE_LIMIT_ENABLED", True)
RATE_LIMIT_REQUESTS = _parse_int_env("RATE_LIMIT_REQUESTS", 120, minimum=1)
RATE_LIMIT_WINDOW_SECONDS = _parse_int_env("RATE_LIMIT_WINDOW_SECONDS", 60, minimum=1)
RATE_LIMIT_EXEMPT_PATHS = _parse_csv_env("RATE_LIMIT_EXEMPT_PATHS", ["/api/health/"])

PUBLIC_PORTAL_TOKEN_MAX_AGE = _parse_int_env(
    "PUBLIC_PORTAL_TOKEN_MAX_AGE",
    30 * 24 * 60 * 60,
    minimum=60,
)

_raw_log_level = os.environ.get("DJANGO_LOG_LEVEL", "INFO").strip().upper()
LOG_LEVEL = _raw_log_level if _raw_log_level in _VALID_LOG_LEVELS else "INFO"

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "structured": {
            "format": "%(asctime)s level=%(levelname)s logger=%(name)s module=%(module)s message=%(message)s",
            "datefmt": "%Y-%m-%dT%H:%M:%S%z",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "structured",
        },
    },
    "root": {
        "handlers": ["console"],
        "level": LOG_LEVEL,
    },
    "loggers": {
        "django": {
            "handlers": ["console"],
            "level": LOG_LEVEL,
            "propagate": False,
        },
        "django.request": {
            "handlers": ["console"],
            "level": "WARNING" if DEBUG else LOG_LEVEL,
            "propagate": False,
        },
        "closeai": {
            "handlers": ["console"],
            "level": LOG_LEVEL,
            "propagate": False,
        },
        "proposals": {
            "handlers": ["console"],
            "level": LOG_LEVEL,
            "propagate": False,
        },
    },
}

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
