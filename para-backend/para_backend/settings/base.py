#!/usr/bin/env python
# vim: ai ts=4 sts=4 et sw=4

import importlib.util
import os
from celery.schedules import crontab
from django.utils.translation import gettext_lazy as _
from kombu import Exchange, Queue
from datetime import timedelta

from para_backend.logging_config import (
    DEFAULT_LOG_BACKUP_COUNT,
    DEFAULT_LOG_MAX_BYTES,
    build_logging_config,
)

# load_dotenv()


def get_env_var(key, default=None):
    return os.environ.get("PARA_BACKEND_%s" % key, default)


# Celery settings
# http://docs.celeryproject.org/en/latest/configuration.html
# https://denibertovic.com/posts/celery-best-practices/
# http://celery.readthedocs.org/en/latest/userguide/monitoring.html

# Broker settings
CELERY_BROKER_URL = get_env_var("CELERY_BROKER_URL", "amqp://guest:guest@localhost//")

#: Only add pickle to this list if your broker is secured
#: from unwanted access (see userguide/security.html)
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TASK_ALWAYS_EAGER = get_env_var("CELERY_TASK_ALWAYS_EAGER", "False") == "True"

CELERY_TASK_DEFAULT_QUEUE = "default"
CELERY_TASK_DEFAULT_EXCHANGE = "para"
CELERY_TASK_DEFAULT_EXCHANGE_TYPE = "direct"
CELERY_TASK_DEFAULT_ROUTING_KEY = "default"
CELERY_ENABLE_UTC = True
CELERY_TIMEZONE = "Asia/Tehran"

_PARA_EXCHANGE = Exchange("para", type="direct")
AQMS_CELERY_QUEUE = get_env_var("AQMS_CELERY_QUEUE", "aqms")

CELERY_TASK_QUEUES = (
    Queue("default", _PARA_EXCHANGE, routing_key="default"),
    Queue("ingestion_db", _PARA_EXCHANGE, routing_key="ingestion_db"),
    Queue("ingestion_cagg", _PARA_EXCHANGE, routing_key="ingestion_cagg"),
    Queue("ingestion_ext_api", _PARA_EXCHANGE, routing_key="ingestion_ext_api"),
    Queue(AQMS_CELERY_QUEUE, _PARA_EXCHANGE, routing_key=AQMS_CELERY_QUEUE),
)

CELERY_TASK_ROUTES = {
    "para_backend.apps.device.tasks.history_data_store": {
        "queue": "ingestion_db",
        "routing_key": "ingestion_db",
    },
    "para_backend.apps.device.tasks.refresh_continuous_aggregates": {
        "queue": "ingestion_cagg",
        "routing_key": "ingestion_cagg",
    },
    "para_backend.apps.device.tasks.flush_pending_cagg_refresh": {
        "queue": "ingestion_cagg",
        "routing_key": "ingestion_cagg",
    },
    "para_backend.apps.device.tasks.sync_latest_thirty_min_sound": {
        "queue": "ingestion_cagg",
        "routing_key": "ingestion_cagg",
    },
    "para_backend.apps.device.tasks.sync_latest_hourly_and_nowcast": {
        "queue": "ingestion_cagg",
        "routing_key": "ingestion_cagg",
    },
    "para_backend.apps.device.tasks.sync_latest_daily_air": {
        "queue": "ingestion_cagg",
        "routing_key": "ingestion_cagg",
    },
    "para_backend.apps.device.tasks.sync_latest_daily_sound": {
        "queue": "ingestion_cagg",
        "routing_key": "ingestion_cagg",
    },
    "para_backend.apps.device.tasks.sync_latest_daily_temperature": {
        "queue": "ingestion_cagg",
        "routing_key": "ingestion_cagg",
    },
    "para_backend.apps.device.tasks.forward_reading_to_municipality": {
        "queue": "ingestion_ext_api",
        "routing_key": "ingestion_ext_api",
    },
    "para_backend.apps.device.tasks.detect_offline_devices": {
        "queue": "ingestion_cagg",
        "routing_key": "ingestion_cagg",
    },
    "para_backend.apps.aqms.tasks.discover_and_dispatch_aqms_submissions": {
        "queue": AQMS_CELERY_QUEUE,
        "routing_key": AQMS_CELERY_QUEUE,
    },
    "para_backend.apps.aqms.tasks.process_device_aqms_queue": {
        "queue": AQMS_CELERY_QUEUE,
        "routing_key": AQMS_CELERY_QUEUE,
    },
    "para_backend.apps.aqms.tasks.sweep_aqms_recovery_queue": {
        "queue": AQMS_CELERY_QUEUE,
        "routing_key": AQMS_CELERY_QUEUE,
    },
    "para_backend.apps.aqms.tasks.recheck_aqms_credentials": {
        "queue": AQMS_CELERY_QUEUE,
        "routing_key": AQMS_CELERY_QUEUE,
    },
    "para_backend.apps.aqms.tasks.scrape_aqms_measurements": {
        "queue": AQMS_CELERY_QUEUE,
        "routing_key": AQMS_CELERY_QUEUE,
    },
    "para_backend.apps.aqms.tasks.prune_aqms_logs": {
        "queue": AQMS_CELERY_QUEUE,
        "routing_key": AQMS_CELERY_QUEUE,
    },
}

CELERY_BEAT_SCHEDULE = {
    "detect-offline-devices": {
        "task": "para_backend.apps.device.tasks.detect_offline_devices",
        "schedule": crontab(minute="*/5"),
    },
    "sync-latest-thirty-min-sound": {
        "task": "para_backend.apps.device.tasks.sync_latest_thirty_min_sound",
        "schedule": crontab(minute="2,32"),
    },
    "sync-latest-hourly-and-nowcast": {
        "task": "para_backend.apps.device.tasks.sync_latest_hourly_and_nowcast",
        "schedule": crontab(minute=3),
    },
    "sync-latest-daily-air": {
        "task": "para_backend.apps.device.tasks.sync_latest_daily_air",
        "schedule": crontab(hour=10, minute=6),
    },
    "sync-latest-daily-sound": {
        "task": "para_backend.apps.device.tasks.sync_latest_daily_sound",
        "schedule": crontab(minute=6),
    },
    "sync-latest-daily-temperature": {
        "task": "para_backend.apps.device.tasks.sync_latest_daily_temperature",
        "schedule": crontab(hour=0, minute=6),
    },
    "aqms-discover-and-dispatch-hourly": {
        "task": "para_backend.apps.aqms.tasks.discover_and_dispatch_aqms_submissions",
        "schedule": crontab(minute=5),
    },
    "aqms-sweep-recovery-queue": {
        "task": "para_backend.apps.aqms.tasks.sweep_aqms_recovery_queue",
        "schedule": crontab(minute="*/10"),
    },
    "aqms-recheck-credentials": {
        "task": "para_backend.apps.aqms.tasks.recheck_aqms_credentials",
        "schedule": crontab(minute="*/15"),
    },
    "aqms-scrape-measurements-hourly": {
        "task": "para_backend.apps.aqms.tasks.scrape_aqms_measurements",
        "schedule": crontab(minute=15),
    },
    "aqms-prune-logs-daily": {
        "task": "para_backend.apps.aqms.tasks.prune_aqms_logs",
        "schedule": crontab(hour=3, minute=30),
    },
}

CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_WORKER_HIJACK_ROOT_LOGGER = False
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_WORKER_SEND_TASK_EVENTS = (
    get_env_var("CELERY_WORKER_SEND_TASK_EVENTS", "True") == "True"
)
CELERY_TASK_SEND_SENT_EVENT = (
    get_env_var("CELERY_TASK_SEND_SENT_EVENT", "True") == "True"
)
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_TASK_SOFT_TIME_LIMIT = int(get_env_var("CELERY_TASK_SOFT_TIME_LIMIT", 120))
CELERY_TASK_TIME_LIMIT = int(get_env_var("CELERY_TASK_TIME_LIMIT", 180))

CELERY_BEAT_SCHEDULER = "django_celery_beat.schedulers:DatabaseScheduler"

# Whether to store the task return values or not.
CELERY_TASK_IGNORE_RESULT = True

# If you still want to store errors, just not successful return values
CELERY_TASK_STORE_ERRORS_EVEN_IF_IGNORED = False

# The backend used to store task results.
# CELERY_RESULT_BACKEND = ''

# Time (in seconds, or a timedelta object) for when after stored task
# tombstones will be deleted.
# CELERY_RESULT_EXPIRES = 0

# Django settings for asil project.

# The top directory for this project. Contains requirements/, manage.py,
# and README.rst, a asil directory with settings etc (see
# PROJECT_PATH), as well as a directory for each Django app added to this
# project.
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))

# The directory with this project's templates, settings, urls, static dir,
# wsgi.py, fixtures, etc.
PROJECT_PATH = os.path.join(PROJECT_ROOT, "para_backend")

DEBUG = get_env_var("DEBUG", "False") == "True"

TEST = get_env_var("TEST", "False") == "True"


def _parse_admins(raw_admins: str):
    if not raw_admins or not raw_admins.strip():
        return (("Sadaf Vafaeipour", "sadaf.v.78@gmail.com"),)
    parsed = []
    for entry in raw_admins.split(","):
        item = entry.strip()
        if not item:
            continue
        if ":" in item:
            name, email = item.split(":", 1)
            parsed.append((name.strip() or email.strip(), email.strip()))
        else:
            parsed.append((item, item))
    return tuple(parsed) or (("Sadaf Vafaeipour", "sadaf.v.78@gmail.com"),)


ADMINS = _parse_admins(get_env_var("ADMINS", ""))

MANAGERS = ADMINS

ALLOWED_HOSTS = get_env_var("ALLOWED_HOSTS", "127.0.0.1,localhost").split(",")

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": get_env_var("DEFAULT_DB_NAME", "para"),
        "USER": get_env_var("DEFAULT_DB_USER", "postgres"),
        "PASSWORD": get_env_var(
            "DEFAULT_DB_PASSWORD", get_env_var("DEFAULT_DB_PASS", "sadafsahel")
        ),
        "HOST": get_env_var("DEFAULT_DB_HOST", "127.0.0.1"),
        "PORT": get_env_var("DEFAULT_DB_PORT", "5432"),
    }
}
DEFAULT_AUTO_FIELD = "django.db.models.AutoField"
# Make this unique, and don't share it with anybody.
SECRET_KEY = get_env_var("SECRET_KEY", "fake-key")

# A list of fallback secret keys for a particular Django installation.
SECRET_KEY_FALLBACKS = get_env_var("SECRET_KEY_FALLBACKS", "").split()

# Local time zone for this installation. Choices can be found here:
# http://en.wikipedia.org/wiki/List_of_tz_zones_by_name
# although not all choices may be available on all operating systems.
# In a Windows environment this must be set to your system time zone.
TIME_ZONE = get_env_var("TIME_ZONE", "Asia/Tehran")

LOCALE_PATHS = (os.path.join(PROJECT_PATH, "locale"),)

# If you set this to False, Django will make some optimizations so as not
# to load the internationalization machinery.
USE_I18N = False

# Language code for this installation. All choices can be found here:
# http://www.i18nguy.com/unicode/language-identifiers.html
LANGUAGE_CODE = get_env_var("LANGUAGE_CODE", "en-us")

_language_cookie_age = get_env_var("LANGUAGE_COOKIE_AGE")
LANGUAGE_COOKIE_AGE = (
    int(_language_cookie_age) if _language_cookie_age else None
)  # None => expires at browser close
LANGUAGE_COOKIE_DOMAIN = get_env_var("LANGUAGE_COOKIE_DOMAIN")
LANGUAGE_COOKIE_HTTPONLY = get_env_var("LANGUAGE_COOKIE_HTTPONLY", "False") == "True"
LANGUAGE_COOKIE_NAME = get_env_var("LANGUAGE_COOKIE_NAME", "_lng")
LANGUAGE_COOKIE_PATH = get_env_var("LANGUAGE_COOKIE_PATH", "/")
LANGUAGE_COOKIE_SAMESITE = get_env_var("LANGUAGE_COOKIE_SAMESITE", "Lax")
LANGUAGE_COOKIE_SECURE = get_env_var("LANGUAGE_COOKIE_SECURE", "False") == "True"

SITE_ID = int(get_env_var("SITE_ID", 1))

SITE_URL = get_env_var("SITE_URL", "http://127.0.0.1/")

# If you set this to False, Django will not use timezone-aware datetimes.
USE_TZ = True

# Absolute filesystem path to the directory that will hold user-uploaded files.
# Example: "/home/media/media.lawrence.com/public/media/"
MEDIA_ROOT = get_env_var("MEDIA_ROOT", os.path.join(PROJECT_ROOT, "public", "media"))


# URL that handles the media served from MEDIA_ROOT. Make sure to use a
# trailing slash.
# Examples: "http://media.lawrence.com/media/", "http://example.com/media/"
MEDIA_URL = get_env_var("MEDIA_URL", "/media/")

# Absolute path to the directory static files should be collected to.
# Don't put anything in this directory yourself; store your static files
# in apps' "static/" subdirectories and in STATICFILES_DIRS.
# Example: "/home/media/media.lawrence.com/public/static/"
STATIC_ROOT = get_env_var("STATIC_ROOT", os.path.join(PROJECT_ROOT, "public", "static"))

# Path to generated static files from JavaScript catalog
STATICI18N_ROOT = os.path.join(
    PROJECT_PATH,
    "static",
)

# URL prefix for static files.
# Example: "http://media.lawrence.com/static/"
STATIC_URL = get_env_var("STATIC_URL", "/static/")

# Additional locations of static files to collect
STATICFILES_DIRS = (os.path.join(PROJECT_PATH, "static"),)

# List of finder classes that know how to find static files in
# various locations.
STATICFILES_FINDERS = (
    "django.contrib.staticfiles.finders.FileSystemFinder",
    "django.contrib.staticfiles.finders.AppDirectoriesFinder",
)

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": False,
        "DIRS": (os.path.join(PROJECT_PATH, "templates"),),
        "OPTIONS": {
            "debug": DEBUG,
            "context_processors": (
                "django.template.context_processors.request",
                "django.template.context_processors.csrf",
            ),
            # List of callables that know how to import templates from
            # various sources.
            "loaders": (
                "django.template.loaders.filesystem.Loader",
                "django.template.loaders.app_directories.Loader",
            ),
        },
    }
]

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
        "OPTIONS": {"user_attributes": ("mobile_number", "email", "username")},
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 8},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# List of compiled regular expression objects representing User-Agent strings
# that are not allowed to visit any page, system-wide.
# https://docs.djangoproject.com/en/dev/ref/settings/#std:setting-DISALLOWED_USER_AGENTS
DISALLOWED_USER_AGENTS = []

# https://docs.djangoproject.com/en/dev/ref/settings/#std:setting-APPEND_SLASH
APPEND_SLASH = get_env_var("APPEND_SLASH", "True") == "True"

# https://docs.djangoproject.com/en/dev/ref/settings/#std:setting-PREPEND_WWW
PREPEND_WWW = get_env_var("PREPEND_WWW", "False") == "True"

MIDDLEWARE = (
    "para_backend.middleware.HealthCheckMiddleware",
    "django.middleware.security.SecurityMiddleware",
    # Adds a few conveniences for perfectionists (i.e. URL rewriting)
    "django.middleware.common.CommonMiddleware",
)

# Security Settings
SECURE_CONTENT_TYPE_NOSNIFF = (
    get_env_var("SECURE_CONTENT_TYPE_NOSNIFF", "True") == "True"
)
SECURE_HSTS_INCLUDE_SUBDOMAINS = (
    get_env_var("SECURE_HSTS_INCLUDE_SUBDOMAINS", "False") == "True"
)
SECURE_HSTS_SECONDS = int(get_env_var("SECURE_HSTS_SECONDS", 0))
SECURE_HSTS_PRELOAD = get_env_var("SECURE_HSTS_PRELOAD", "False") == "True"
SECURE_SSL_REDIRECT = get_env_var("SECURE_SSL_REDIRECT", "False") == "True"
SECURE_SSL_HOST = get_env_var("SECURE_SSL_HOST")
SECURE_REDIRECT_EXEMPT = [
    r for r in get_env_var("SECURE_REDIRECT_EXEMPT", "").split(",") if r
]

USE_X_FORWARDED_HOST = get_env_var("USE_X_FORWARDED_HOST", "False") == "True"
USE_X_FORWARDED_PORT = get_env_var("USE_X_FORWARDED_PORT", "False") == "True"
if get_env_var("SECURE_PROXY_SSL_HEADER", "False") == "True":  # pragma: no cover
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

REDIS_CACHE_URL = get_env_var("REDIS_URL", "redis://127.0.0.1:6379/0")

_MEMCACHED_URL = get_env_var("MEMCACHED_URL")
_SESSION_REDIS_URL = get_env_var("SESSION_REDIS_URL", "redis://127.0.0.1:6379/1")

if TEST:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "para-test-cache",
        },
        "sessions": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "para-test-sessions",
        },
    }
else:  # pragma: no cover
    _session_cache_key_prefix = get_env_var(
        "SESSION_CACHE_KEY_PREFIX", "sess%s" % SITE_ID
    )
    _sessions_cache = (
        {
            "BACKEND": "django.core.cache.backends.memcached.PyMemcacheCache",
            "LOCATION": _MEMCACHED_URL,
            "KEY_PREFIX": _session_cache_key_prefix,
        }
        if _MEMCACHED_URL
        else {
            "BACKEND": "django_redis.cache.RedisCache",
            "LOCATION": _SESSION_REDIS_URL,
            "KEY_PREFIX": _session_cache_key_prefix,
            "OPTIONS": {
                "CLIENT_CLASS": "django_redis.client.DefaultClient",
            },
        }
    )
    CACHES = {
        "default": {
            "BACKEND": "django_redis.cache.RedisCache",
            "LOCATION": REDIS_CACHE_URL,
            "KEY_PREFIX": get_env_var("CACHE_KEY_PREFIX", "s%s" % SITE_ID),
            "OPTIONS": {
                "CLIENT_CLASS": "django_redis.client.DefaultClient",
                "IGNORE_EXCEPTIONS": True,
            },
        },
        "sessions": _sessions_cache,
    }

CACHE_MIDDLEWARE_ALIAS = "default"
CACHE_MIDDLEWARE_KEY_PREFIX = get_env_var("CACHE_MIDDLEWARE_KEY_PREFIX", "middleware")
CACHE_MIDDLEWARE_SECONDS = 600
LOGIN_URL = get_env_var("LOGIN_URL", "/login")

ROOT_URLCONF = "para_backend.urls"

# Python dotted path to the WSGI application used by Django's runserver.
WSGI_APPLICATION = "para_backend.wsgi.application"

FIXTURE_DIRS = (os.path.join(PROJECT_PATH, "fixtures"),)

# Centralized container-separated logging configuration.
# Every container shares ``logs/`` (mounted as ``./logs:/app/logs``) and writes
# into ``logs/<service_name>/{info,warning,error}.log`` (plus ``debug.log`` in
# DEBUG mode), while Shiraz Municipality forwarding writes to
# ``logs/municipality_shrz/{access,error}.log``.
LOG_DIR = get_env_var("LOG_DIR", os.path.join(PROJECT_ROOT, "logs"))
LOG_FORMAT = get_env_var("LOG_FORMAT", "readable")
LOG_MAX_BYTES = int(get_env_var("LOG_MAX_BYTES", DEFAULT_LOG_MAX_BYTES))
LOG_BACKUP_COUNT = int(get_env_var("LOG_BACKUP_COUNT", DEFAULT_LOG_BACKUP_COUNT))
SHRZ_MUNICIPALITY_LOG_MAX_BYTES = int(
    get_env_var("SHRZ_MUNICIPALITY_LOG_MAX_BYTES", LOG_MAX_BYTES)
)
SHRZ_MUNICIPALITY_LOG_BACKUP_COUNT = int(
    get_env_var("SHRZ_MUNICIPALITY_LOG_BACKUP_COUNT", LOG_BACKUP_COUNT)
)
LOG_TO_FILE = get_env_var("LOG_TO_FILE", "False" if TEST else "True") == "True"
LOG_TO_CONSOLE = get_env_var("LOG_TO_CONSOLE", "True") == "True"
LOG_SQL = get_env_var("LOG_SQL", "False") == "True"


def configure_service_logging(
    default_service_name: str, *, include_municipality: bool = True
):
    service_name = get_env_var("LOG_SERVICE", default_service_name)
    return service_name, build_logging_config(
        log_dir=LOG_DIR,
        service_name=service_name,
        debug=DEBUG,
        log_format=LOG_FORMAT,
        max_bytes=LOG_MAX_BYTES,
        backup_count=LOG_BACKUP_COUNT,
        municipality_max_bytes=SHRZ_MUNICIPALITY_LOG_MAX_BYTES,
        municipality_backup_count=SHRZ_MUNICIPALITY_LOG_BACKUP_COUNT,
        log_to_file=LOG_TO_FILE,
        log_to_console=LOG_TO_CONSOLE,
        log_sql=LOG_SQL,
        include_municipality=include_municipality,
    )


LOG_SERVICE_NAME, LOGGING = configure_service_logging("default")

INSTALLED_APPS = (
    # Internal Django Apps
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.staticfiles",
    "para_backend.apps.accounts",
    "para_backend.apps.device",
    "para_backend.apps.mytimescale",
    "para_backend.apps.aqms",
    "para_backend.apps.survey",
    "para_backend.apps.error_pages",
    # "django.contrib.sites",
    # Include app here if you use custom User
    # External Apps
    # "django_cleanup",
    # Project Apps
)
if importlib.util.find_spec("django_celery_beat") is not None:
    INSTALLED_APPS += ("django_celery_beat",)
if DEBUG:  # pragma: no cover
    INSTALLED_APPS += ("django_extensions",)

# if DEBUG:  # pragma: no cover
#     INSTALLED_APPS += ("django_extensions",)

# PHONENUMBER_DEFAULT_REGION = get_env_var("PHONENUMBER_DEFAULT_REGION")
#  A temporary file is used when upload exceeds FILE_UPLOAD_MAX_MEMORY_SIZE.
# See also https://docs.djangoproject.com/en/3.0/ref/settings/#file-upload-max-memory-size
FILE_UPLOAD_MAX_MEMORY_SIZE = int(get_env_var("FILE_UPLOAD_MAX_MEMORY_SIZE", 2621440))
# If this isn’t given or is None, you’ll get operating-system dependent behavior.
# On most platforms, temporary files will have a mode of 0o600,
# and files saved from memory will be saved using the system’s standard umask.
# In django 3.0 the default is 0o644
# In older versions, the default value is None.
# See also https://docs.djangoproject.com/en/3.0/ref/settings/#file-upload-permissions
FILE_UPLOAD_PERMISSIONS = 0o644
UPLOAD_PATH = get_env_var("UPLOAD_PATH", "ups/")

# Subject-line prefix for email messages sent.
EMAIL_SUBJECT_PREFIX = _("[Asil] ")

DEFAULT_FROM_EMAIL = get_env_var(
    "DEFAULT_FROM_EMAIL", "Salehian <noreply@salehianasil.com>"
)

SERVER_EMAIL = get_env_var("SERVER_EMAIL", "server@salehianasil.com")

# Set model for using in authentication
AUTH_USER_MODEL = "accounts.User"

CSRF_COOKIE_AGE = int(
    get_env_var("CSRF_COOKIE_AGE", 2 * 24 * 60 * 60)
)  # Default: 2 days
CSRF_COOKIE_DOMAIN = get_env_var("CSRF_COOKIE_DOMAIN")
CSRF_COOKIE_HTTPONLY = get_env_var("CSRF_COOKIE_HTTPONLY", "False") == "True"
CSRF_COOKIE_NAME = get_env_var("CSRF_COOKIE_NAME", "csrftoken")
CSRF_COOKIE_PATH = get_env_var("CSRF_COOKIE_PATH", "/")
CSRF_COOKIE_SAMESITE = get_env_var("CSRF_COOKIE_SAMESITE", "Strict")
CSRF_COOKIE_SECURE = get_env_var("CSRF_COOKIE_SECURE", "False") == "True"
CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in get_env_var("CSRF_TRUSTED_ORIGINS", "").split(",")
    if origin.strip()
]
CSRF_FAILURE_VIEW = "para_backend.apps.error_pages.views.csrf_failure"

# Controls where Django stores session data (backed by CACHES[SESSION_CACHE_ALIAS]).
SESSION_ENGINE = "django.contrib.sessions.backends.cache"
SESSION_CACHE_ALIAS = get_env_var("SESSION_CACHE_ALIAS", "sessions")

SESSION_COOKIE_AGE = int(
    get_env_var("SESSION_COOKIE_AGE", 2 * 24 * 60 * 60)
)  # Default: 2 days
SESSION_COOKIE_DOMAIN = get_env_var("SESSION_COOKIE_DOMAIN")
SESSION_COOKIE_HTTPONLY = get_env_var("SESSION_COOKIE_HTTPONLY", "True") == "True"
SESSION_COOKIE_NAME = get_env_var("SESSION_COOKIE_NAME", "sessionid")
SESSION_COOKIE_PATH = get_env_var("SESSION_COOKIE_PATH", "/")
SESSION_COOKIE_SAMESITE = get_env_var("SESSION_COOKIE_SAMESITE", "Strict")
SESSION_COOKIE_SECURE = get_env_var("SESSION_COOKIE_SECURE", "False") == "True"

SESSION_EXPIRE_AT_BROWSER_CLOSE = (
    get_env_var("SESSION_EXPIRE_AT_BROWSER_CLOSE", "True") == "True"
)
EMAIL_BACKEND = get_env_var(
    "EMAIL_BACKEND", "django.core.mail.backends.smtp.EmailBackend"
)
# The host to use for sending email.
EMAIL_HOST = get_env_var("EMAIL_HOST", "smtp.mailgun.org")

# Username to use for the SMTP server defined in EMAIL_HOST.
EMAIL_HOST_USER = get_env_var("EMAIL_HOST_USER", "")

# Password to use for the SMTP server defined in EMAIL_HOST.
EMAIL_HOST_PASSWORD = get_env_var("EMAIL_HOST_PASSWORD", "")

# Port to use for the SMTP server defined in EMAIL_HOST.
EMAIL_PORT = int(get_env_var("EMAIL_PORT", 587))

# Whether to use a TLS (secure) connection when talking to the SMTP server.
EMAIL_USE_TLS = get_env_var("EMAIL_USE_TLS", "True") == "True"

# Shiraz Municipality forwarding settings (shared by ingestion, worker, and tests)
SHRZ_MUNICIPALITY_API_BASE_URL = get_env_var("SHRZ_MUNICIPALITY_API_BASE_URL", "")
SHRZ_MUNICIPALITY_API_URL = get_env_var(
    "SHRZ_MUNICIPALITY_API_URL", "http://127.0.0.1/aqs/fake/"
)
SHRZ_MUNICIPALITY_AUTH_TOKEN = get_env_var("SHRZ_MUNICIPALITY_AUTH_TOKEN", "")
SHRZ_MUNICIPALITY_API_TIMEOUT = int(get_env_var("SHRZ_MUNICIPALITY_API_TIMEOUT", 5))
SHRZ_MUNICIPALITY_HTTP_METHOD = get_env_var("SHRZ_MUNICIPALITY_HTTP_METHOD", "POST")
SHRZ_MUNICIPALITY_VERIFY_SSL = (
    get_env_var("SHRZ_MUNICIPALITY_VERIFY_SSL", "True") == "True"
)
# Master env switch for municipality alert emails (also toggleable live in Django Admin).
SHRZ_MUNICIPALITY_EMAIL_ALERTS_ENABLED = (
    get_env_var("SHRZ_MUNICIPALITY_EMAIL_ALERTS_ENABLED", "True") == "True"
)
SHRZ_MUNICIPALITY_ALERT_RECIPIENTS = [
    addr.strip()
    for addr in get_env_var("SHRZ_MUNICIPALITY_ALERT_RECIPIENTS", "").split(",")
    if addr.strip()
]
SHRZ_MUNICIPALITY_ALERT_ON_RECOVERY = (
    get_env_var("SHRZ_MUNICIPALITY_ALERT_ON_RECOVERY", "True") == "True"
)
SHRZ_MUNICIPALITY_ALERT_REMINDER_HOURS = int(
    get_env_var("SHRZ_MUNICIPALITY_ALERT_REMINDER_HOURS", 0)
)
SHRZ_MUNICIPALITY_DB_FLUSH_INTERVAL_SECONDS = int(
    get_env_var("SHRZ_MUNICIPALITY_DB_FLUSH_INTERVAL_SECONDS", 30)
)

# Offline device detection & notification settings (default threshold: > 60 minutes)
OFFLINE_DEVICE_THRESHOLD_MINUTES = int(
    get_env_var("OFFLINE_DEVICE_THRESHOLD_MINUTES", 60)
)
OFFLINE_DEVICE_EMAIL_ALERTS_ENABLED = (
    get_env_var("OFFLINE_DEVICE_EMAIL_ALERTS_ENABLED", "True") == "True"
)
OFFLINE_DEVICE_ALERT_RECIPIENTS = [
    addr.strip()
    for addr in get_env_var("OFFLINE_DEVICE_ALERT_RECIPIENTS", "").split(",")
    if addr.strip()
]
OFFLINE_DEVICE_ALERT_ON_RECOVERY = (
    get_env_var("OFFLINE_DEVICE_ALERT_ON_RECOVERY", "True") == "True"
)
OFFLINE_DEVICE_ALERT_REMINDER_HOURS = int(
    get_env_var("OFFLINE_DEVICE_ALERT_REMINDER_HOURS", 0)
)
OFFLINE_DEVICE_MONITOR_TEST_DEVICES = (
    get_env_var("OFFLINE_DEVICE_MONITOR_TEST_DEVICES", "False") == "True"
)

# US EPA AQI breakpoint profile: "legacy" (EPA-454/B-18-007, default) or "epa_2024" (EPA-454/B-24-002)
AQI_STANDARD = get_env_var("AQI_STANDARD", "legacy")

# Default dj-rest-auth configuration (session login, no authtoken table required).
REST_AUTH = {
    "SESSION_LOGIN": True,
    "USE_JWT": False,
    "TOKEN_MODEL": None,
}

# Whether 3-minute (granularity=0) latest map data is publicly readable without login.
# When False (default), 3-minute latest requires authentication + station access,
# while all other granularities (hourly, 30m, 12h NowCast, 24h, daily, etc.) are public.
PUBLIC_3M_LATEST_ENABLED = (
    get_env_var("PUBLIC_3M_LATEST_ENABLED", "False") == "True"
)

# Mount Django Admin on panel URLs only when explicitly enabled (default: True in DEBUG/TEST, False in prod).
ENABLE_DJANGO_ADMIN = (
    get_env_var("ENABLE_DJANGO_ADMIN", "True" if (DEBUG or TEST) else "False")
    == "True"
)

# -----------------------------------------------------------------------------
# AQMS Integration Settings (Outbound Submission + Inbound Scraping)
# -----------------------------------------------------------------------------
# Primary Fernet master key for encrypting recoverable AQMS credentials at rest.
# Generate with: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
AQMS_ENCRYPTION_KEY = get_env_var("AQMS_ENCRYPTION_KEY", "")
# Comma- or whitespace-separated previous Fernet keys for zero-downtime key rotation.
AQMS_ENCRYPTION_KEY_FALLBACKS = [
    k.strip()
    for k in get_env_var("AQMS_ENCRYPTION_KEY_FALLBACKS", "").replace(",", " ").split()
    if k.strip()
]

AQMS_LOGIN_URL = get_env_var(
    "AQMS_LOGIN_URL", "https://aqms.doe.ir/Service/v1/login/"
)
AQMS_INSERT_URL = get_env_var(
    "AQMS_INSERT_URL", "https://aqms.doe.ir/Service/api/v2/GasHourly/Insert"
)
AQMS_SCRAPE_BASE_URL = get_env_var("AQMS_SCRAPE_BASE_URL", "https://aqms.doe.ir")
AQMS_VERIFY_SSL = get_env_var("AQMS_VERIFY_SSL", "True") == "True"

AQMS_CONNECT_TIMEOUT = int(get_env_var("AQMS_CONNECT_TIMEOUT", 10))
AQMS_READ_TIMEOUT = int(get_env_var("AQMS_READ_TIMEOUT", 40))
AQMS_AUTH_TIMEOUT = int(get_env_var("AQMS_AUTH_TIMEOUT", 30))
AQMS_SCRAPE_TIMEOUT = int(get_env_var("AQMS_SCRAPE_TIMEOUT", 30))

AQMS_EXPIRY_WARNING_DAYS = int(get_env_var("AQMS_EXPIRY_WARNING_DAYS", 14))
AQMS_DEFAULT_BATCH_SIZE = int(get_env_var("AQMS_DEFAULT_BATCH_SIZE", 24))
AQMS_MAX_BATCHES_PER_RUN = int(get_env_var("AQMS_MAX_BATCHES_PER_RUN", 10))
AQMS_AUTH_RECHECK_INTERVAL_MINUTES = int(
    get_env_var("AQMS_AUTH_RECHECK_INTERVAL_MINUTES", 60)
)
AQMS_AUTH_RECHECK_MAX_INTERVAL_MINUTES = int(
    get_env_var("AQMS_AUTH_RECHECK_MAX_INTERVAL_MINUTES", 360)
)
AQMS_AUTH_LOG_RETENTION_DAYS = int(get_env_var("AQMS_AUTH_LOG_RETENTION_DAYS", 90))
AQMS_SUBMISSION_LOG_RETENTION_DAYS = int(
    get_env_var("AQMS_SUBMISSION_LOG_RETENTION_DAYS", 90)
)
AQMS_SCRAPE_LOG_RETENTION_DAYS = int(get_env_var("AQMS_SCRAPE_LOG_RETENTION_DAYS", 30))
AQMS_SCRAPE_LOOKBACK_HOURS = int(get_env_var("AQMS_SCRAPE_LOOKBACK_HOURS", 3))
AQMS_WAITING_DATA_GRACE_HOURS = int(get_env_var("AQMS_WAITING_DATA_GRACE_HOURS", 24))
AQMS_IN_FLIGHT_STALE_MINUTES = int(get_env_var("AQMS_IN_FLIGHT_STALE_MINUTES", 10))
AQMS_MAX_AUTO_DISCOVERY_DAYS = int(get_env_var("AQMS_MAX_AUTO_DISCOVERY_DAYS", 30))

# Optional per-pollutant scaling multipliers (e.g. {"CO": 0.001} if CO ppb -> ppm is ever required).
AQMS_POLLUTANT_SCALE_FACTORS = {}

# External Shiraz SARV source for non-local Shiraz AQMS stations
SHIRAZ_SARV_BASE_URL = get_env_var("SHIRAZ_SARV_BASE_URL", "https://back.shiraz.ir/sarv")
SHIRAZ_SARV_API_TOKEN = get_env_var("SHIRAZ_SARV_API_TOKEN", "")
SHIRAZ_SARV_TIMEOUT = int(get_env_var("SHIRAZ_SARV_TIMEOUT", 15))
SHIRAZ_SARV_VERIFY_SSL = get_env_var("SHIRAZ_SARV_VERIFY_SSL", "True") == "True"
