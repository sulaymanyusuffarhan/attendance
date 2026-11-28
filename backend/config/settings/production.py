import os
from .base import *  # noqa: F401,F403

DEBUG = False

if SECRET_KEY.startswith("dev-only-"):
    raise RuntimeError("Production deployment requires a strong DJANGO_SECRET_KEY environment variable.")

SECURE_SSL_REDIRECT = os.environ.get("SECURE_SSL_REDIRECT", "True").lower() in {"1", "true", "yes"}
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
X_FRAME_OPTIONS = "DENY"
