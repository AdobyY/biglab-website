import os
import re

from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.core.validators import URLValidator

from .base import *


def required_env(name):
    value = os.environ.get(name, "").strip()
    if not value:
        raise ImproperlyConfigured(f"The {name} environment variable is required.")
    return value


def env_bool(name, default=False):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.lower() in {"1", "true", "yes", "on"}


def env_list(name, *, required=False):
    raw = required_env(name) if required else os.environ.get(name, "")
    return [item.strip() for item in raw.split(",") if item.strip()]

DEBUG = False
SERVE_PUBLIC_IMAGE_RENDITIONS = env_bool("SERVE_PUBLIC_IMAGE_RENDITIONS", True)

MIDDLEWARE.insert(1, "whitenoise.middleware.WhiteNoiseMiddleware")

SECRET_KEY = required_env("DJANGO_SECRET_KEY")
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", required=True)
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS")
WAGTAILADMIN_BASE_URL = required_env("WAGTAILADMIN_BASE_URL").rstrip("/")
SEO_USE_WAGTAIL_SITE_ORIGIN = True

# Production is expected to run behind an HTTPS reverse proxy.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", True)
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_HSTS_SECONDS", "3600"))
SECURE_HSTS_INCLUDE_SUBDOMAINS = env_bool(
    "DJANGO_HSTS_INCLUDE_SUBDOMAINS", False
)
SECURE_HSTS_PRELOAD = env_bool("DJANGO_HSTS_PRELOAD", False)
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"

# Optional GA4 tracking on public pages, after the visitor grants consent.
GOOGLE_ANALYTICS_MEASUREMENT_ID = os.environ.get("GOOGLE_ANALYTICS_MEASUREMENT_ID", "").strip()
if GOOGLE_ANALYTICS_MEASUREMENT_ID and not re.fullmatch(r"G-[A-Z0-9]+", GOOGLE_ANALYTICS_MEASUREMENT_ID):
    raise ImproperlyConfigured("GOOGLE_ANALYTICS_MEASUREMENT_ID must be a GA4 web measurement ID starting with G-.")

GOOGLE_ANALYTICS_PRIVACY_URL = os.environ.get("GOOGLE_ANALYTICS_PRIVACY_URL", "").strip()
if GOOGLE_ANALYTICS_PRIVACY_URL:
    try:
        URLValidator(schemes=["https"])(GOOGLE_ANALYTICS_PRIVACY_URL)
    except ValidationError as error:
        raise ImproperlyConfigured("GOOGLE_ANALYTICS_PRIVACY_URL must be an HTTPS URL.") from error

# The public newsletter requires SMTP. Without it, password reset mails use the console.
EMAIL_HOST = os.environ.get("EMAIL_HOST", "").strip()
NEWSLETTER_EMAIL_ENABLED = bool(EMAIL_HOST)
if NEWSLETTER_EMAIL_ENABLED:
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
    EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
    EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
    EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
    DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL") or EMAIL_HOST_USER or "webmaster@localhost"
else:
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

# Must match build.py so collectstatic and runtime use the same storage.
STORAGES["staticfiles"]["BACKEND"] = (
    "whitenoise.storage.CompressedStaticFilesStorage"
)

# Runtime secrets and security settings come exclusively from the environment.
from config.observability import configure_sentry

configure_sentry(debug=DEBUG)
