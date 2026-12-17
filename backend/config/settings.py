# region Imports ===============================================================================
import logging
import os
from datetime import timedelta
from logging import LogRecord
from pathlib import Path

import environ
import sentry_sdk

# endregion ========================================================================================

# region Project ENV ===================================================================

BASE_DIR = Path(__file__).resolve().parent.parent

# Environ detection
env = environ.Env()
ENVIRONMENT = env("ENVIRONMENT", default="local")
# Dynamically determine the env file path
env_file = os.path.join(BASE_DIR, f".{ENVIRONMENT}.env")

if os.path.exists(env_file):
    env.read_env(
        env_file, overwrite=True
    )  # Env takes precedence over shell / pc configured vars

# Core settings
SECRET_KEY = env("SECRET_KEY")
DATABASE_URL = env("DATABASE_URL")
DEBUG = ENVIRONMENT == "development" or ENVIRONMENT == "local"
EXTERNAL_PASS = env("EXTERNAL_PASS")

# App configuration
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
DATA_UPLOAD_MAX_NUMBER_FIELDS = 2500
PAGE_SIZE = 10
USER_LIST_PAGE_SIZE = 250
FILE_UPLOAD_PERMISSIONS = None  # Use default operating system file permissions
# URL Configuration — no trailing slashes (REST API best practice)
APPEND_SLASH = False


# API configurations
EXTERNAL_PASS = env("EXTERNAL_PASS")
IT_ASSETS_ACCESS_TOKEN = env("IT_ASSETS_ACCESS_TOKEN", default="")
IT_ASSETS_USER = env("IT_ASSETS_USER", default="")
IT_ASSETS_URLS = env("IT_ASSETS_URL", default="")

# Maintainer email
MAINTAINER_EMAIL = env("MAINTAINER_EMAIL", default="maintainer@dbca.wa.gov.au")

# Domain configuration
DOMAINS = {
    "main": env("MAIN_DOMAIN"),
}


# Site URL configuration
if DEBUG:
    SITE_URL = DOMAINS["main"]
    INSTANCE_URL = "http://127.0.0.1:8000/"
else:
    SITE_URL = f"https://{DOMAINS['main']}"
    INSTANCE_URL = SITE_URL
SITE_URL_HTTP = SITE_URL if DEBUG else f"https://{DOMAINS['main']}"


# Tesseract OCR binary path (auto-detected via shutil.which, or override via env)
import shutil as _shutil  # noqa: E402

TESSERACT_CMD = env(
    "TESSERACT_CMD",
    default=_shutil.which("tesseract") or "/usr/bin/tesseract",
)

# Prince server configuration
PRINCE_SERVER_URL = env("PRINCE_SERVER_URL", default="")
if not DEBUG and not PRINCE_SERVER_URL:
    PRINCE_SERVER_URL = str(BASE_DIR)

# endregion ========================================================================================

# region Internationalisation ==========================================================
TIME_ZONE = "Australia/Perth"
TZ = "Australia/Perth"
LANGUAGE_CODE = "en-au"
USE_I18N = True
USE_TZ = True

# endregion ========================================================================================

# region Media, Roots and Storage =====================================================
ROOT_URLCONF = "config.urls"
STATIC_URL = "/static/"
STATIC_ROOT = os.path.join(BASE_DIR, "staticfiles")

if DEBUG:
    # Development: Use local file storage
    MEDIA_URL = "/files/"
    MEDIA_ROOT = os.path.join(BASE_DIR, "files")
    STORAGES = {
        "default": {
            "BACKEND": "django.core.files.storage.FileSystemStorage",
        },
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
        },
    }
else:
    # Production: Use Azure Blob Storage
    AZURE_ACCOUNT_NAME = env("AZURE_ACCOUNT_NAME")
    AZURE_ACCOUNT_KEY = env("AZURE_ACCOUNT_KEY")
    AZURE_CONTAINER = env("AZURE_CONTAINER", default="media")
    STORAGES = {
        "default": {
            "BACKEND": "storages.backends.azure_storage.AzureStorage",
            "OPTIONS": {
                "azure_container": AZURE_CONTAINER,
                "account_name": AZURE_ACCOUNT_NAME,
                "account_key": AZURE_ACCOUNT_KEY,
            },
        },
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
        },
    }


# endregion ========================================================================================

# region Email Config =========================================================
# Email backend — can be overridden via EMAIL_BACKEND env var.
# Default: SMTP relay (internal mail-relay.lan.fyi)
# For development: set EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend
if env("EMAIL_BACKEND", default=""):
    EMAIL_BACKEND = env("EMAIL_BACKEND")
elif ENVIRONMENT in ("development", "local"):
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
else:
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"

# SMTP relay config
EMAIL_HOST = env("EMAIL_HOST", default="mail-relay.lan.fyi")
EMAIL_PORT = env.int("EMAIL_PORT", default=587)

DEFAULT_FROM_EMAIL = env(
    "DEFAULT_FROM_EMAIL", default="Cannabis <cannabis-noreply@dbca.wa.gov.au>"
)
ENVELOPE_EMAIL_RECIPIENTS = [MAINTAINER_EMAIL]
ENVELOPE_USE_HTML_EMAIL = True

# endregion ========================================================================================

# region Database =============================================================
# DATABASES = {"default": dj_database_url.config()}
# DATABASES = {"default": dj_database_url.parse(DATABASE_URL)}
DATABASES = {"default": env.db()}

# Prod database optimisations
if not DEBUG:
    DATABASES["default"].update(
        {
            "CONN_MAX_AGE": 60,  # Connection pooling
            # Replaces any OPTIONS parsed from DATABASE_URL, so set them here
            "OPTIONS": {
                "connect_timeout": 30,
                # Refuse unencrypted database connections
                "sslmode": "require",
                # "read_timeout": 60, # Invalid in this version
                # "write_timeout": 60, # Invalid in this version
            },
        }
    )

# endregion ========================================================================================

# region Auth =========================================================
AUTH_USER_MODEL = "users.User"
AUTHENTICATION_BACKENDS = ("django.contrib.auth.backends.ModelBackend",)
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

# endregion ========================================================================================

# region CORS, CSRF and Hosts =========================================================

# Get unique domains
if DEBUG:
    ALLOWED_HOSTS = [
        "127.0.0.1",
        "localhost",
        "0.0.0.0",  # nosec B104
        "127.0.0.1:3000",
        "127.0.0.1:8000",
        "0.0.0.0:8000",
    ]
else:
    ALLOWED_HOSTS = list(set(DOMAINS.values())) + ["localhost"]

# Remove duplicates
ALLOWED_HOSTS = list(set(ALLOWED_HOSTS))

# CSRF trusted origins
if DEBUG:
    CSRF_TRUSTED_ORIGINS = [
        "http://127.0.0.1:3000",
        "http://127.0.0.1:8000",
        "http://127.0.0.1",
        "http://localhost:3000",
        "http://localhost:8000",
        "http://localhost",
        "http://0.0.0.0:3000",
        "http://0.0.0.0:8000",
        "http://0.0.0.0",
    ]
else:
    CSRF_TRUSTED_ORIGINS = [f"https://{domain}" for domain in DOMAINS.values()]

# Per-environment cookie name scoping. The session and CSRF cookies are only
# used by the Django admin; the API authenticates with bearer tokens.
#
# In staging and production the names carry the __Host- prefix: browsers then
# reject the cookie unless it is Secure, has Path=/ and has no Domain
# attribute, so another site under the parent domain cannot set or overwrite
# it. Local development runs on plain http, where browsers refuse __Host-
# cookies, so it keeps unprefixed names.
CSRF_COOKIE_NAMES = {
    "local": "cannabis_dev_csrf",
    "development": "cannabis_dev_csrf",
    "staging": "__Host-cannabis_test_csrf",
    "production": "__Host-cannabis_csrf",
}
CSRF_COOKIE_NAME = CSRF_COOKIE_NAMES.get(ENVIRONMENT, "cannabis_csrf")

SESSION_COOKIE_NAMES = {
    "local": "cannabis_dev_sessionid",
    "development": "cannabis_dev_sessionid",
    "staging": "__Host-cannabis_test_sessionid",
    "production": "__Host-cannabis_sessionid",
}
SESSION_COOKIE_NAME = SESSION_COOKIE_NAMES.get(ENVIRONMENT, "cannabis_sessionid")

CORS_ALLOW_CREDENTIALS = True
CORS_ALLOW_METHODS = [
    "GET",
    "POST",
    "OPTIONS",
    "PUT",
    "PATCH",
    "DELETE",
]
CORS_ALLOW_HEADERS = [
    "X-CSRFToken",
    "Content-Type",
    "Authorization",
    "x-request-id",
    "Cache-Control",
    "Pragma",
]

if DEBUG:
    CORS_ALLOWED_ORIGIN_REGEXES = [
        r"^http://127\.0\.0\.1:3000$",
        r"^http://localhost:3000$",
    ]
# else: # handled by nginx
#     if not hasattr(globals(), "_CORS_CONFIGURED"):
#         CORS_ALLOWED_ORIGINS = [f"https://{domain}" for domain in ALLOWED_HOSTS]
#         print(f"DEBUG: CORS_ALLOWED_ORIGINS = {CORS_ALLOWED_ORIGINS}")
#         globals()["_CORS_CONFIGURED"] = True


if not DEBUG:
    # Since frontend and API share the same origin, and there is a single domain,
    # Cookie domain is intentionally not set — Django defaults to the exact host
    # (cannabis.dbca.wa.gov.au or cannabis-test.dbca.wa.gov.au). The __Host-
    # cookie names also require that no domain is set and that the path is /.
    SESSION_COOKIE_PATH = "/"
    CSRF_COOKIE_PATH = "/"

    # SameSite=Lax is appropriate for same-origin (frontend + API on same host)
    CSRF_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SAMESITE = "Lax"

    # Security settings
    CSRF_COOKIE_SECURE = True
    SESSION_COOKIE_SECURE = True

    # Additional security headers (handled by Nginx)
    # SECURE_SSL_REDIRECT = True
    # SECURE_HSTS_SECONDS = 31536000  # 1 year
    # SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    # SECURE_HSTS_PRELOAD = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_BROWSER_XSS_FILTER = True
    X_FRAME_OPTIONS = "DENY"


# endregion ========================================================================================

# region Application definitions ======================================================
SYSTEM_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
]

THIRD_PARTY_APPS = [
    "rest_framework",
    "corsheaders",
    "rest_framework_simplejwt",
    # Enables refresh-token blacklisting on rotation (BLACKLIST_AFTER_ROTATION).
    "rest_framework_simplejwt.token_blacklist",
]

CUSTOM_APPS = [
    "common.apps.CommonConfig",
    "users.apps.UsersConfig",
    "police.apps.PoliceConfig",
    "defendants.apps.DefendantsConfig",
    "cases.apps.CasesConfig",
]

INSTALLED_APPS = SYSTEM_APPS + THIRD_PARTY_APPS + CUSTOM_APPS

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "common.middleware.SecurityHeadersMiddleware",  # CSP, Cache-Control, Referrer-Policy
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    # "config.dbca_middleware.DBCAMiddleware", # wont be creating accounts via Auth2/SSO
    "django.middleware.common.CommonMiddleware",
    "common.middleware.AdminOnlyCsrfMiddleware",  # CSRF only for /admin/ routes
    "common.middleware.SecurityAuditMiddleware",  # Security audit logging
    "common.middleware.APIRequestLoggingMiddleware",  # Failure-only API request logging
    "common.middleware.PracticeModeMiddleware",  # Per-user practice-mode request context
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]


TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [
            BASE_DIR / "templates",
        ],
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

WSGI_APPLICATION = "config.wsgi.application"

# endregion ========================================================================================

# region Cache Configuration ======================================================
# Import cache keys, TTL values, and Redis availability flag
from config.cache_settings import (  # noqa: E402, F401
    CACHE_KEYS,
    CACHE_TTL,
    CACHES,
    REDIS_AVAILABLE,
)

# endregion ========================================================================================


# region JWT =======================================================================

REST_FRAMEWORK = {
    "EXCEPTION_HANDLER": "config.exception_handler.custom_exception_handler",
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
        # "rest_framework.authentication.SessionAuthentication", #no django admin
    ],
    "DEFAULT_PAGINATION_CLASS": "config.pagination.StandardResultsSetPagination",
    "PAGE_SIZE": 25,  # Default page size for all paginated views (matches frontend default)
    "PAGE_SIZE_QUERY_PARAM": "limit",  # Allow frontend to control page size via ?limit=X
    "MAX_PAGE_SIZE": 100,  # Maximum allowed page size
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "100/hour",
        "user": "1000/hour",
        "system_settings": "100/hour",  # Limit system settings updates (increased for admin use)
        "password_reset": "5/hour",  # Limit password reset requests per IP
        "password_reset_email": "10/hour",  # Limit password reset emails per IP
        "reset_code_verification": "20/hour",  # Limit reset code verification attempts per IP
    },
}
# Access tokens are short-lived and silently refreshed by the frontend.
# The refresh token lifetime defines how long a user can stay away before
# being forced to log in again. With rotation enabled, each refresh issues a
# fresh 30-day refresh token, so an active user stays signed in indefinitely
# while an inactive user is logged out after one month.
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=60),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=30),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
    "SIGNING_KEY": SECRET_KEY,
    "ALGORITHM": "HS256",
}
# endregion ========================================================================================


# region Logs and Tracking =======================================================================
SENTRY_URL = env("SENTRY_URL", default="")
if SENTRY_URL:
    # Monitoring must never stop the app starting: a malformed DSN or an
    # option the installed sentry-sdk no longer accepts is reported and the
    # app runs without Sentry.
    try:
        sentry_sdk.init(
            environment=ENVIRONMENT,
            dsn=SENTRY_URL,
            traces_sample_rate=1.0,
            # Profile while a traced request runs (sentry-sdk 3 replacement for
            # profiles_sample_rate).
            profile_session_sample_rate=1.0,
            profile_lifecycle="trace",
        )
    except Exception as error:  # noqa: BLE001
        import warnings

        warnings.warn(
            f"Sentry could not be started ({type(error).__name__}: {error}); "
            "continuing without error monitoring.",
            RuntimeWarning,
            stacklevel=1,
        )


class ColoredFormatter(logging.Formatter):
    def color_string(self, string, color):
        colors = {
            "blue": "\033[94m",
            "cyan": "\033[96m",
            "green": "\033[92m",
            "white": "\033[97m",
            "yellow": "\033[93m",
            "red": "\033[91m",
        }
        ft = f"{colors[color]}{string}\033[0m"
        return ft

    def format(self, record: LogRecord) -> str:
        log_message = super().format(record)
        level = ""
        time = self.formatTime(record, "%d-%m-%Y @ %H:%M:%S")
        traceback = ""
        # time = self.formatTime(record, "%Y-%m-%d %H:%M:%S")

        if record.levelname == "DEBUG" or record.levelname == "INFO":
            level = self.color_string(f"[{record.levelname}] {record.message}", "white")
            self.color_string(log_message, "white")
        elif record.levelname == "WARNING":
            level = self.color_string(
                f"[{record.levelname}] {record.message}", "yellow"
            )
            self.color_string(log_message, "white")
        elif record.levelname == "ERROR":
            level = self.color_string(f"[{record.levelname}] {record.message}", "red")
            self.color_string(log_message, "white")

        if record.levelname == "ERROR":
            traceback += f"{record.exc_text}"

        if len(traceback) > 1 and traceback != "None":
            return f"{self.color_string(time, 'blue')} {level}\n{traceback}"
        else:
            return f"{self.color_string(time, 'blue')} {level}"


LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "colored": {
            "()": "config.settings.ColoredFormatter",
        },
    },
    "handlers": {
        "console": {
            "level": "INFO",
            "class": "logging.StreamHandler",
            "formatter": "colored",
            "filters": [],
        }
    },
    "loggers": {
        **{
            logger_name: {
                "handlers": ["console"],
                "level": "WARNING",
                "propagate": False,
            }
            for logger_name in (
                "django",
                "django.db.backends",
                "django.template",
                "core",
                # Third-party loggers that dump full HTTP request/response
                # headers at INFO. Quietened so only real problems surface.
                "azure",
                "azure.core.pipeline.policies.http_logging_policy",
                "urllib3",
            )
        },
        # Client errors (4xx) are already reported once by the failure-only
        # request middleware ("[API] 4xx ... by <user>"). Django's own
        # "Unauthorized: /path" / "Bad Request: /path" lines on the
        # django.request logger would duplicate that, so only let genuine
        # server errors (5xx, logged at ERROR) through here.
        "django.request": {
            "handlers": ["console"],
            "level": "ERROR",
            "propagate": False,
        },
        # The dev server's per-request access log ("GET ... 200") is pure
        # noise next to the action/read audit. Keep only failed-to-serve
        # lines by holding it at ERROR.
        "django.server": {
            "handlers": ["console"],
            "level": "ERROR",
            "propagate": False,
        },
        # Action logs use settings.LOGGER (logger name "config.settings"); the
        # failure-only request middleware uses "api.request". Both must reach
        # the console at INFO regardless of the root level.
        "config.settings": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
        "api.request": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
    },
    "root": {
        "level": "DEBUG",
        "handlers": ["console"],
    },
}

LOGGER = logging.getLogger(__name__)

# endregion ========================================================================================
