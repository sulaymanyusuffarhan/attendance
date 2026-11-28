"""
Core models: Offices, Permissions, Roles, Users, UserRoles, SystemSettings, Notifications, AuditLogs.
"""
import base64
import hashlib
import hmac
import re
import secrets
import struct
import time
import unicodedata
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.core.exceptions import PermissionDenied
from django.db import models
from django.utils import timezone


def normalize_username_part(value: str) -> str:
    """Normalize a name component into ASCII lowercase alphanumeric characters."""
    normalized = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode("ascii")
    cleaned = re.sub(r"[^a-zA-Z0-9]", "", normalized).lower()
    return cleaned or "user"


def generate_unique_username(first_name: str, surname: str, existing_checker=None) -> str:
    """
    Generate normalized firstname.lastname username (e.g., john.doe) and resolve collisions
    with deterministic numeric suffixes (john.doe2, john.doe3, ...).
    """
    base = f"{normalize_username_part(first_name)}.{normalize_username_part(surname)}"
    if existing_checker is None:
        existing_checker = lambda candidate: User.objects.filter(username__iexact=candidate).exists()
    if not existing_checker(base):
        return base
    counter = 2
    while existing_checker(f"{base}{counter}"):
        counter += 1
    return f"{base}{counter}"


def generate_temporary_password() -> str:
    """Generate a unique cryptographically strong temporary password per account."""
    alphabet_upper = "ABCDEFGHJKLMNPQRSTUVWXYZ"
    alphabet_lower = "abcdefghijkmnopqrstuvwxyz"
    digits = "23456789"
    specials = "!@#$%&*"
    core = [
        secrets.choice(alphabet_upper),
        secrets.choice(alphabet_upper),
        secrets.choice(alphabet_lower),
        secrets.choice(alphabet_lower),
        secrets.choice(digits),
        secrets.choice(digits),
        secrets.choice(specials),
    ]
    pool = alphabet_upper + alphabet_lower + digits + specials
    core.extend(secrets.choice(pool) for _ in range(7))
    secrets.SystemRandom().shuffle(core)
    return "".join(core)


def generate_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def verify_totp_code(secret: str, code: str, window: int = 1) -> bool:
    """RFC 6238 TOTP verification without external paid dependencies."""
    if not secret or not code or not code.isdigit() or len(code) != 6:
        return False
    padded = secret.upper() + "=" * ((8 - len(secret) % 8) % 8)
    try:
        key = base64.b32decode(padded, casefold=True)
    except Exception:
        return False
    current_step = int(time.time() // 30)
    for offset in range(-window, window + 1):
        counter = struct.pack(">Q", current_step + offset)
        digest = hmac.new(key, counter, hashlib.sha1).digest()
        pos = digest[-1] & 0x0F
        truncated = struct.unpack(">I", digest[pos : pos + 4])[0] & 0x7FFFFFFF
        token = f"{truncated % 1000000:06d}"
        if hmac.compare_digest(token, code):
            return True
    return False


class Office(models.Model):
    code = models.CharField(max_length=32, unique=True, db_index=True)
    name = models.CharField(max_length=120, unique=True)
    city = models.CharField(max_length=80, default="Dar es Salaam")
    region = models.CharField(max_length=80, default="Dar es Salaam")
    address = models.TextField(blank=True, default="")
    device_identifiers = models.JSONField(default=list, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "offices"
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.code})"


class SystemPermission(models.Model):
    code = models.CharField(max_length=80, unique=True, db_index=True)
    name = models.CharField(max_length=150)
    module = models.CharField(max_length=60, db_index=True)
    description = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "permissions"
        ordering = ["module", "code"]

    def __str__(self) -> str:
        return self.code


class Role(models.Model):
    SYSTEM_ADMIN = "SYSTEM_ADMIN"
    IT_ADMIN = "IT_ADMIN"
    HR_ADMIN = "HR_ADMIN"
    HR_OFFICER = "HR_OFFICER"
    DIRECTOR = "DIRECTOR"
    SECTION_MANAGER = "SECTION_MANAGER"
    TEAM_LEAD = "TEAM_LEAD"
    SHIFT_COORDINATOR = "SHIFT_COORDINATOR"
    EMPLOYEE = "EMPLOYEE"

    code = models.CharField(max_length=50, unique=True, db_index=True)
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True, default="")
    is_system_role = models.BooleanField(default=True)
    requires_org_scope = models.BooleanField(default=False)
    permissions = models.ManyToManyField(SystemPermission, related_name="roles", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "roles"
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.code})"


class UserManager(BaseUserManager):
    def create_user(self, username: str, password: str = None, **extra_fields):
        if not username:
            raise ValueError("Username is required")
        normalized_username = username.strip().lower()
        email = self.normalize_email(extra_fields.pop("email", "") or "")
        user = self.model(username=normalized_username, email=email, **extra_fields)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_superuser(self, username: str, password: str = None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)
        extra_fields.setdefault("must_change_password", False)
        return self.create_user(username=username, password=password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    username = models.CharField(max_length=120, unique=True, db_index=True)
    email = models.EmailField(blank=True, default="", db_index=True)
    full_name = models.CharField(max_length=200, blank=True, default="")
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    must_change_password = models.BooleanField(default=True)
    password_changed_at = models.DateTimeField(null=True, blank=True)
    failed_login_attempts = models.PositiveIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)
    mfa_enabled = models.BooleanField(default=False)
    mfa_secret = models.CharField(max_length=64, blank=True, default="")
    session_version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = UserManager()

    USERNAME_FIELD = "username"
    REQUIRED_FIELDS = []

    class Meta:
        db_table = "users"
        ordering = ["username"]

    def __str__(self) -> str:
        return self.username

    def is_locked(self) -> bool:
        return bool(self.locked_until and self.locked_until > timezone.now())

    def record_failed_login(self):
        self.failed_login_attempts += 1
        max_attempts = getattr(settings, "MAX_FAILED_LOGIN_ATTEMPTS", 5)
        lockout_mins = getattr(settings, "ACCOUNT_LOCKOUT_MINUTES", 15)
        if self.failed_login_attempts >= max_attempts:
            self.locked_until = timezone.now() + timedelta(minutes=lockout_mins)
        self.save(update_fields=["failed_login_attempts", "locked_until", "updated_at"])

    def reset_failed_logins(self):
        if self.failed_login_attempts or self.locked_until:
            self.failed_login_attempts = 0
            self.locked_until = None
            self.save(update_fields=["failed_login_attempts", "locked_until", "updated_at"])

    def active_role_assignments(self):
        today = timezone.localdate()
        return (
            self.user_roles.filter(is_active=True)
            .filter(models.Q(effective_from__isnull=True) | models.Q(effective_from__lte=today))
            .filter(models.Q(effective_to__isnull=True) | models.Q(effective_to__gte=today))
            .select_related("role", "organizational_unit", "office")
        )

    def role_codes(self) -> set[str]:
        codes = {ur.role.code for ur in self.active_role_assignments()}
        if self.is_superuser:
            codes.add(Role.SYSTEM_ADMIN)
        return codes

    def permission_codes(self) -> set[str]:
        if self.is_superuser:
            return set(SystemPermission.objects.values_list("code", flat=True))
        role_ids = [ur.role_id for ur in self.active_role_assignments()]
        if not role_ids:
            return set()
        return set(
            SystemPermission.objects.filter(roles__id__in=role_ids).values_list("code", flat=True)
        )

    def has_perm_code(self, code: str) -> bool:
        if self.is_superuser:
            return True
        return code in self.permission_codes()


class UserRole(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="user_roles")
    role = models.ForeignKey(Role, on_delete=models.CASCADE, related_name="user_assignments")
    organizational_unit = models.ForeignKey(
        "organization.OrganizationalUnit",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="scoped_user_roles",
    )
    office = models.ForeignKey(
        Office,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="scoped_user_roles",
    )
    effective_from = models.DateField(null=True, blank=True)
    effective_to = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    assigned_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="granted_user_roles",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "user_roles"
        indexes = [
            models.Index(fields=["user", "is_active"]),
            models.Index(fields=["role", "is_active"]),
        ]

    def __str__(self) -> str:
        scope = f" @ {self.organizational_unit.code}" if self.organizational_unit_id else ""
        return f"{self.user.username} -> {self.role.code}{scope}"


class SystemSetting(models.Model):
    key = models.CharField(max_length=100, unique=True, db_index=True)
    value = models.JSONField(default=dict)
    category = models.CharField(max_length=60, default="GENERAL", db_index=True)
    description = models.TextField(blank=True, default="")
    is_editable = models.BooleanField(default=True)
    updated_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="updated_settings",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "system_settings"
        ordering = ["category", "key"]

    def __str__(self) -> str:
        return self.key


class Notification(models.Model):
    CATEGORY_CHOICES = [
        ("SHIFT", "Weekly Shift"),
        ("LEAVE_EXCEPTION", "Leave & Exception"),
        ("OFFICIAL_DUTY", "Official Duty & Travel"),
        ("ANOMALY", "Attendance Anomaly"),
        ("HR_REVIEW", "HR Verification"),
        ("REPORT_PROCESSING", "Report Processing"),
        ("SECURITY", "Account & Security"),
    ]

    recipient = models.ForeignKey(User, on_delete=models.CASCADE, related_name="notifications")
    title = models.CharField(max_length=200)
    message = models.TextField()
    category = models.CharField(max_length=40, choices=CATEGORY_CHOICES, default="HR_REVIEW", db_index=True)
    link_path = models.CharField(max_length=255, blank=True, default="")
    is_read = models.BooleanField(default=False, db_index=True)
    read_at = models.DateTimeField(null=True, blank=True)
    email_sent = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "notifications"
        ordering = ["-created_at"]


class AuditLog(models.Model):
    actor = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_events",
    )
    actor_username = models.CharField(max_length=120, blank=True, default="")
    action = models.CharField(max_length=100, db_index=True)
    module = models.CharField(max_length=60, db_index=True)
    target_type = models.CharField(max_length=80, blank=True, default="")
    target_id = models.CharField(max_length=80, blank=True, default="")
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=300, blank=True, default="")
    before_state = models.JSONField(null=True, blank=True)
    after_state = models.JSONField(null=True, blank=True)
    remarks = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "audit_logs"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["module", "action"]),
            models.Index(fields=["target_type", "target_id"]),
        ]

    def delete(self, *args, **kwargs):
        raise PermissionDenied("Institutional audit trail records are immutable and cannot be deleted.")
