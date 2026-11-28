"""
Secure initial administrator bootstrap procedure.
Never hardcodes production credentials: generates a one-time cryptographic password
if BOOTSTRAP_ADMIN_PASSWORD is not supplied via environment variable.
"""
import os

from django.core.management.base import BaseCommand

from apps.core.models import Role, User, UserRole, generate_temporary_password
from apps.core.services import ensure_rbac_seeded
from apps.organization.services import seed_official_tbc_structure
from apps.schedules.models import seed_default_schedules_and_holidays


class Command(BaseCommand):
    help = "Seeds TBC RBAC roles, official organogram, default schedules, and provisions an initial System Administrator if none exists."

    def add_arguments(self, parser):
        parser.add_argument("--username", type=str, default=os.environ.get("BOOTSTRAP_ADMIN_USERNAME", "sys.admin"))
        parser.add_argument("--email", type=str, default=os.environ.get("BOOTSTRAP_ADMIN_EMAIL", "sys.admin@tbc.go.tz"))

    def handle(self, *args, **options):
        ensure_rbac_seeded()
        seed_official_tbc_structure()
        seed_default_schedules_and_holidays()

        username = options["username"].strip().lower()
        email = options["email"].strip()
        env_password = os.environ.get("BOOTSTRAP_ADMIN_PASSWORD", "").strip()

        existing = User.objects.filter(username=username).first()
        if existing:
            self.stdout.write(self.style.SUCCESS(f"Bootstrap administrator '{username}' already exists."))
            return

        password = env_password or generate_temporary_password()
        user = User.objects.create_user(
            username=username,
            email=email,
            password=password,
            full_name="TBC System Administrator (Bootstrap)",
            is_staff=True,
            is_superuser=True,
            must_change_password=not bool(env_password),
        )
        sys_role = Role.objects.get(code=Role.SYSTEM_ADMIN)
        UserRole.objects.get_or_create(user=user, role=sys_role, defaults={"is_active": True})

        self.stdout.write(self.style.SUCCESS("=" * 72))
        self.stdout.write(self.style.SUCCESS("TBC-AIHRMS INITIAL SYSTEM ADMINISTRATOR PROVISIONED"))
        self.stdout.write(self.style.SUCCESS(f"  Username: {user.username}"))
        if not env_password:
            self.stdout.write(self.style.WARNING(f"  One-Time Temporary Password: {password}"))
            self.stdout.write(self.style.WARNING("  (Must be changed immediately upon first sign-in.)"))
        self.stdout.write(self.style.SUCCESS("=" * 72))
