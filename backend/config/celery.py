import os
from celery import Celery

env = os.environ.get("DJANGO_ENV", "development").lower()
default_module = f"config.settings.{env}" if env in {"development", "testing", "production"} else "config.settings.development"
os.environ.setdefault("DJANGO_SETTINGS_MODULE", default_module)

app = Celery("tbc_aihrms")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
