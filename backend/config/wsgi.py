import os
from django.core.wsgi import get_wsgi_application

env = os.environ.get("DJANGO_ENV", "development").lower()
default_module = f"config.settings.{env}" if env in {"development", "testing", "production"} else "config.settings.development"
os.environ.setdefault("DJANGO_SETTINGS_MODULE", default_module)

application = get_wsgi_application()
