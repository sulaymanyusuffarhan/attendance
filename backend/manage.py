#!/usr/bin/env python
"""Django administrative utility for TBC-AIHRMS."""
import os
import sys


def main():
    env = os.environ.get("DJANGO_ENV", "development").lower()
    default_module = f"config.settings.{env}" if env in {"development", "testing", "production"} else "config.settings.development"
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", default_module)
    from django.core.management import execute_from_command_line

    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
