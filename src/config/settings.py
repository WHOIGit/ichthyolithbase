# pyright: reportArgumentType=false
"""
Django settings for ichthyolithbase.

Deployment-specific values come from environment variables; see `dotenv` at the
repo root for the full list.

https://docs.djangoproject.com/en/6.1/topics/settings/
https://docs.djangoproject.com/en/6.1/ref/settings/
"""

from datetime import timedelta
from pathlib import Path

import environ
from django.utils.csp import CSP

# src/
BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env()
# Fallback for running outside `nix develop` or compose (e.g. from an IDE).
# Variables already in the environment take precedence.
environ.Env.read_env(BASE_DIR.parent / ".env", parse_comments=True)


SECRET_KEY = env("DJANGO_SECRET_KEY")
DEBUG = env.bool("DJANGO_DEBUG", default=False)
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=[])
CSRF_TRUSTED_ORIGINS = env.list("DJANGO_CSRF_TRUSTED_ORIGINS", default=[])
# The CSRF secret lives in the session, not a csrftoken cookie: pages carry the
# token in <meta name="csrf-token"> for the scripts (base.html, api.js).
CSRF_USE_SESSIONS = True

# Behind a TLS-terminating reverse proxy (Apache/nginx) that sets
# X-Forwarded-Proto. Off for local development over plain HTTP.
if env.bool("DJANGO_BEHIND_TLS_PROXY", default=False):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = True


# Application definition

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    "ninja",
    "axes",
    "accounts",
    "api",
    "webapp",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    # Last, as django-axes requires.
    "axes.middleware.AxesMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"


# Database
# PostgreSQL when POSTGRES_DB is set (local unix socket via `db-start` in nix
# develop, or Postgres in compose/prod); SQLite fallback for lightweight dev
# stacks such as `ichthyoflow-deploy/compose.dev.yaml`.

_postgres_db = env("POSTGRES_DB", default="")
if _postgres_db:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": _postgres_db,
            "USER": env("POSTGRES_USER", default="ichthyolithbase"),
            "PASSWORD": env("POSTGRES_PASSWORD", default=""),
            "HOST": env("POSTGRES_HOST", default=""),
            "PORT": env.int("POSTGRES_PORT", default=5432),
        }
    }
else:
    _sqlite_path = Path(env("DJANGO_SQLITE_PATH", default=str(BASE_DIR.parent / ".run" / "db.sqlite3")))
    if not _sqlite_path.is_absolute():
        _sqlite_path = BASE_DIR.parent / _sqlite_path
    _sqlite_path.parent.mkdir(parents=True, exist_ok=True)
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": _sqlite_path,
        }
    }


# Authentication

AUTH_USER_MODEL = "accounts.User"
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "/"

AUTHENTICATION_BACKENDS = [
    # First: refuses logins while a username and address are locked out.
    "axes.backends.AxesStandaloneBackend",
    "django.contrib.auth.backends.ModelBackend",
]

# Login rate limiting (django-axes): after 5 failed logins for one username from
# one address, that pair is locked out for 15 minutes.
AXES_FAILURE_LIMIT = 5
AXES_COOLOFF_TIME = timedelta(minutes=15)
AXES_LOCKOUT_PARAMETERS = [["username", "ip_address"]]
AXES_RESET_ON_SUCCESS = True
AXES_IPWARE_PROXY_COUNT = 0
AXES_IPWARE_META_PRECEDENCE_ORDER = ["HTTP_X_FORWARDED_FOR", "REMOTE_ADDR"]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]


# Content Security Policy
# Scripts only from our own static files: the web app uses Alpine's CSP build,
# whose attribute expressions need no eval, and no inline <script>. Inline
# styles stay allowed (Alpine's :style bindings); Bootstrap's CSS uses data:
# images. The API docs page, which loads Swagger from a CDN, is exempt.

SECURE_CSP = {
    "default-src": [CSP.SELF],
    "script-src": [CSP.SELF],
    "style-src": [CSP.SELF, CSP.UNSAFE_INLINE],
    "img-src": [CSP.SELF, "data:"],
    "object-src": [CSP.NONE],
    "base-uri": [CSP.SELF],
    "form-action": [CSP.SELF],
    "frame-ancestors": [CSP.NONE],
}


# Internationalization

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True


# Static files (CSS, JavaScript, Images)

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]


# Email

MAILERS = {
    "default": {
        "BACKEND": "django.core.mail.backends.console.EmailBackend",
    },
}


# Upstream services (ichthyolith-db, Prefect / ichthyoflow, S3 / RustFS)

ICHTHYOLITH_DB_URL = env("ICHTHYOLITH_DB_URL", default="")
ICHTHYOLITH_DB_TOKEN = env("ICHTHYOLITH_DB_TOKEN", default="")

PREFECT_API_URL = env("PREFECT_API_URL", default="")
PREFECT_UI_URL = env("PREFECT_UI_URL", default="")

ICHTHYOFLOW_S3_ENDPOINT = env("ICHTHYOFLOW_S3_ENDPOINT", default="")
ICHTHYOFLOW_S3_BUCKET = env("ICHTHYOFLOW_S3_BUCKET", default="paleofishes")
ICHTHYOFLOW_S3_PATH_STYLE = env.bool("ICHTHYOFLOW_S3_PATH_STYLE", default=True)
ICHTHYOFLOW_S3_ROOT_PREFIX = env("ICHTHYOFLOW_S3_ROOT_PREFIX", default="ichthyolith_imagery/")
ICHTHYOFLOW_S3_MODELS_PREFIX = env("ICHTHYOFLOW_S3_MODELS_PREFIX", default="models/")
ICHTHYOFLOW_S3_INBOX_PREFIX = env("ICHTHYOFLOW_S3_INBOX_PREFIX", default="ichthyoflow_inbox/")
AWS_ACCESS_KEY_ID = env("AWS_ACCESS_KEY_ID", default="")
AWS_SECRET_ACCESS_KEY = env("AWS_SECRET_ACCESS_KEY", default="")
AWS_REGION = env("AWS_REGION", default="us-east-1")


# Logging: everything to stdout, so it shows up in `docker compose logs`.

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {
        "console": {"class": "logging.StreamHandler"},
    },
    "root": {"handlers": ["console"], "level": "INFO"},
    "loggers": {
        "django": {"handlers": ["console"], "level": "INFO", "propagate": False},
        "httpx": {"level": "WARNING"},
    },
}
