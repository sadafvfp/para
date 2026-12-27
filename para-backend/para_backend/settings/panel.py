#!/usr/bin/env python
# vim: ai ts=4 sts=4 et sw=4

from .base import *  # NOQA
from django.utils.translation import gettext_lazy as _

ROOT_URLCONF = "para_backend.urls.panel"

LOG_SERVICE_NAME, LOGGING = configure_service_logging(
    "api_panel", include_municipality=False
)

USE_I18N = False

LANGUAGES = (("en-us", _("English")),)

TEMPLATES[0]["OPTIONS"] = {
    "debug": DEBUG,
    "context_processors": (
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
        "django.template.context_processors.request",
        "django.template.context_processors.i18n",
        "django.template.context_processors.static",
        "django.template.context_processors.csrf",
    ),
    # List of callables that know how to import templates from
    # various sources.
    "loaders": (
        "django.template.loaders.filesystem.Loader",
        "django.template.loaders.app_directories.Loader",
    ),
}

# https://docs.djangoproject.com/en/dev/ref/settings/#std:setting-X_FRAME_OPTIONS
X_FRAME_OPTIONS = "DENY"

MIDDLEWARE = (
    "para_backend.middleware.HealthCheckMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "para_backend.middleware.DisablePatchMiddleware",
    # Enables session support.
    "django.contrib.sessions.middleware.SessionMiddleware",
    # Adds a few conveniences for perfectionists (i.e. URL rewriting)
    "django.middleware.common.CommonMiddleware",
    # Adds protection against Cross Site Request Forgeries
    "django.middleware.csrf.CsrfViewMiddleware",
    # Adds the user attribute, representing the currently-logged-in user
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    # Enables cookie- and session-based message support.
    "django.contrib.messages.middleware.MessageMiddleware",
    # Simple clickjacking protection via the X-Frame-Options header.
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
)

INSTALLED_APPS += (
    # Internal Django Apps
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.admin",
    # Third-party API apps
    "rest_framework",
    "corsheaders",
    # Project apps
    "para_backend.apps.custom",
    "para_backend.apps.aqi",
    "para_backend.apps.api_panel",
)


def get_drf_env_var(key, default=None):
    return get_env_var("DRF_%s" % key, default)


REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework.authentication.SessionAuthentication",
    ),
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "DEFAULT_FILTER_BACKENDS": [],
    "DEFAULT_PAGINATION_CLASS": "para_backend.apps.custom.pagination.LargeResultsSetPagination",
    "PAGE_SIZE": int(get_drf_env_var("PAGE_SIZE", 24)),
    "SEARCH_PARAM": get_drf_env_var("SEARCH_PARAM", "search"),
    "ORDERING_PARAM": get_drf_env_var("ORDERING_PARAM", "ordering"),
    "DEFAULT_VERSIONING_CLASS": "rest_framework.versioning.AcceptHeaderVersioning",
    "DEFAULT_VERSION": get_drf_env_var("DEFAULT_VERSION", "1.0"),
    "ALLOWED_VERSIONS": [
        v for v in get_drf_env_var("ALLOWED_VERSIONS", "1.0").split(",") if v
    ],
    "VERSION_PARAM": get_drf_env_var("VERSION_PARAM", "version"),
    "URL_FORMAT_OVERRIDE": get_drf_env_var("URL_FORMAT_OVERRIDE", "format"),
    "FORMAT_SUFFIX_KWARG": get_drf_env_var("FORMAT_SUFFIX_KWARG", "format"),
    "EXCEPTION_HANDLER": "rest_framework.views.exception_handler",
    "NON_FIELD_ERRORS_KEY": get_drf_env_var("NON_FIELD_ERRORS_KEY", "non_field_errors"),
}

CORS_ALLOW_ALL_ORIGINS = get_env_var("CORS_ORIGIN_ALLOW_ALL", "False") == "True"
CORS_ALLOWED_ORIGINS = [
    i.strip() for i in get_env_var("CORS_ORIGIN_WHITELIST", "").split(",") if i.strip()
]
CORS_ALLOWED_ORIGIN_REGEXES = [
    i.strip()
    for i in get_env_var("CORS_ORIGIN_REGEX_WHITELIST", "").split(",")
    if i.strip()
]
_cors_allow_methods = [
    i.strip() for i in get_env_var("CORS_ALLOW_METHODS", "").split(",") if i.strip()
]
if _cors_allow_methods:
    CORS_ALLOW_METHODS = _cors_allow_methods
CORS_ALLOW_CREDENTIALS = get_env_var("CORS_ALLOW_CREDENTIALS", "True") == "True"

# CKEDITOR_UPLOAD_PATH = get_env_var("CKEDITOR_UPLOAD_PATH ", "ups/")
# CKEDITOR_IMAGE_BACKEND = "pillow"
# CKEDITOR_ALLOW_NONIMAGE_FILES = False
# CKEDITOR_CONFIGS = {
#     "default": {
#         "toolbar": "custom",
#         "toolbar_custom": [
#             ["Format", "Bold", "Italic", "Underline", "SpellChecker", "Undo", "Redo"],
#             ["Link", "Unlink", "Anchor"],
#             ["TextColor", "BGColor"],
#             ["Smiley", "SpecialChar"],
#             ["HorizontalRule"],
#             ["Source"],
#         ],
#     },
# }

RECAPTCHA_DOMAIN = get_env_var("RECAPTCHA_DOMAIN", "www.google.com")
if DEBUG or TEST:
    RECAPTCHA_PUBLIC_KEY = "6LeIxAcTAAAAAJcZVRqyHh71UMIEGNQ_MXjiZKhI"
    RECAPTCHA_PRIVATE_KEY = "6LeIxAcTAAAAAGG-vFI1TnRWxMZNFuojJ4WifJWe"
    SILENCED_SYSTEM_CHECKS = ["captcha.recaptcha_test_key_error"]

else:  # pragma: no cover
    RECAPTCHA_PUBLIC_KEY = get_env_var("RECAPTCHA_PUBLIC_KEY", "")
    RECAPTCHA_PRIVATE_KEY = get_env_var("RECAPTCHA_PRIVATE_KEY", "")

SESSION_ENGINE = "django.contrib.sessions.backends.cache"
SESSION_CACHE_ALIAS = get_env_var("SESSION_CACHE_ALIAS", "sessions")

# Isolated auth cookies and session keyspace for the panel backend so logging in/out
# on `dashboard-api` never collides with or shares sessions with `back` (public API).
SESSION_COOKIE_NAME = get_env_var("SESSION_COOKIE_NAME", "panel_sessionid")
CSRF_COOKIE_NAME = get_env_var("CSRF_COOKIE_NAME", "panel_csrftoken")
if not TEST:  # pragma: no cover
    CACHES = {
        **CACHES,
        "sessions": {
            **CACHES["sessions"],
            "KEY_PREFIX": get_env_var(
                "SESSION_CACHE_KEY_PREFIX", "panel_sess%s" % SITE_ID
            ),
        },
    }
