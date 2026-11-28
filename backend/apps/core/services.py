"""
Audit logging, in-app + optional email notifications, and system configuration helpers.
"""
from typing import Any, Iterable, Optional

from django.conf import settings
from django.core.mail import send_mail

from .models import AuditLog, Notification, Role, SystemPermission, SystemSetting, User


def get_client_ip(request) -> Optional[str]:
    if request is None:
        return None
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    if xff:
        return xff.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def record_audit(
    *,
    actor: Optional[User] = None,
    actor_username: str = "",
    action: str,
    module: str,
    target_type: str = "",
    target_id: Any = "",
    request=None,
    before_state: Optional[dict] = None,
    after_state: Optional[dict] = None,
    remarks: str = "",
) -> AuditLog:
    username = actor_username or (actor.username if actor else "system")
    user_agent = ""
    if request is not None:
        user_agent = (request.META.get("HTTP_USER_AGENT") or "")[:300]
    return AuditLog.objects.create(
        actor=actor if (actor and actor.pk) else None,
        actor_username=username,
        action=action,
        module=module,
        target_type=target_type,
        target_id=str(target_id) if target_id is not None else "",
        ip_address=get_client_ip(request),
        user_agent=user_agent,
        before_state=before_state,
        after_state=after_state,
        remarks=remarks,
    )


def notify_users(
    recipients: Iterable[User],
    *,
    title: str,
    message: str,
    category: str = "HR_REVIEW",
    link_path: str = "",
) -> list[Notification]:
    created = []
    seen_ids = set()
    email_enabled = get_setting_value("email_notifications_enabled", settings.EMAIL_NOTIFICATIONS_ENABLED)
    for user in recipients:
        if not user or not user.is_active or user.id in seen_ids:
            continue
        seen_ids.add(user.id)
        email_sent = False
        if email_enabled and user.email:
            try:
                send_mail(
                    subject=f"[TBC-AIHRMS] {title}",
                    message=message,
                    from_email=settings.DEFAULT_FROM_EMAIL,
                    recipient_list=[user.email],
                    fail_silently=True,
                )
                email_sent = True
            except Exception:
                email_sent = False
        created.append(
            Notification.objects.create(
                recipient=user,
                title=title,
                message=message,
                category=category,
                link_path=link_path,
                email_sent=email_sent,
            )
        )
    return created


def notify_roles(
    role_codes: Iterable[str],
    *,
    title: str,
    message: str,
    category: str = "HR_REVIEW",
    link_path: str = "",
    unit_id: Optional[int] = None,
) -> list[Notification]:
    qs = User.objects.filter(
        is_active=True,
        user_roles__is_active=True,
        user_roles__role__code__in=list(role_codes),
    )
    if unit_id is not None:
        from django.db.models import Q

        qs = qs.filter(
            Q(user_roles__organizational_unit__isnull=True)
            | Q(user_roles__organizational_unit_id=unit_id)
        )
    return notify_users(qs.distinct(), title=title, message=message, category=category, link_path=link_path)


def get_setting_value(key: str, default: Any = None) -> Any:
    setting = SystemSetting.objects.filter(key=key).first()
    if setting is None:
        return default
    return setting.value.get("value", default) if isinstance(setting.value, dict) and "value" in setting.value else setting.value


DEFAULT_PERMISSIONS = [
    ("system.configure", "Manage System Configuration & Health", "SYSTEM"),
    ("users.manage", "Manage User Accounts & Role Assignments", "USERS"),
    ("audit.view", "View Institutional Audit Trail", "AUDIT"),
    ("biometrics.upload_report", "Upload ZKTeco Attendance PDF Reports", "BIOMETRICS"),
    ("biometrics.manage_imports", "Inspect Extraction Logs, Reprocess & Manage Aliases", "BIOMETRICS"),
    ("org.manage_official_structure", "Manage Official Institutional Organogram", "ORGANIZATION"),
    ("org.manage_operational_subdivisions", "Manage Operational Subsections & Teams", "ORGANIZATION"),
    ("hr.manage_employees", "Create, Edit, Import & Transfer Employees", "EMPLOYEES"),
    ("hr.review_attendance", "Analyze Attendance, Anomalies & Investigate Cases", "ATTENDANCE"),
    ("hr.approve_exceptions", "Approve Leave, Official Duty & Attendance Exceptions", "ATTENDANCE"),
    ("schedules.manage_templates", "Configure Working Schedule Templates & Holidays", "SCHEDULES"),
    ("schedules.manage_weekly_shifts", "Prepare, Assign & Publish Weekly Shifts", "SCHEDULES"),
    ("duty.manage_assignments", "Record & Amend Official Duty and Field Travel", "DUTY"),
    ("duty.submit_verification", "Submit Supervisor Explanations & Verification Requests", "DUTY"),
    ("analytics.view_institutional", "View Full Institutional Attendance Analytics", "ANALYTICS"),
    ("analytics.view_scoped", "View Scoped Organizational Unit Attendance Analytics", "ANALYTICS"),
    ("reports.export", "Generate & Export Institutional Reports", "REPORTS"),
    ("self.access", "Access Personal Attendance Profile, Shifts & Requests", "SELF_SERVICE"),
]

ROLE_MATRIX = {
    Role.SYSTEM_ADMIN: (
        "System Administrator",
        "Manages application configuration, users, roles, backups, and system operations.",
        False,
        [
            "system.configure",
            "users.manage",
            "audit.view",
            "org.manage_official_structure",
            "org.manage_operational_subdivisions",
            "analytics.view_institutional",
            "reports.export",
            "self.access",
        ],
    ),
    Role.IT_ADMIN: (
        "IT Administrator",
        "Uploads ZKTeco reports, inspects extraction results, manages technical imports and system logs. Cannot approve HR exceptions.",
        False,
        [
            "biometrics.upload_report",
            "biometrics.manage_imports",
            "audit.view",
            "self.access",
        ],
    ),
    Role.HR_ADMIN: (
        "HR Administrator",
        "Manages employees, official organogram, working schedules, leave, official duty, exceptions, and institutional reports.",
        False,
        [
            "org.manage_official_structure",
            "org.manage_operational_subdivisions",
            "hr.manage_employees",
            "hr.review_attendance",
            "hr.approve_exceptions",
            "schedules.manage_templates",
            "schedules.manage_weekly_shifts",
            "duty.manage_assignments",
            "analytics.view_institutional",
            "analytics.view_scoped",
            "reports.export",
            "audit.view",
            "self.access",
        ],
    ),
    Role.HR_OFFICER: (
        "HR Officer",
        "Analyzes attendance, reviews anomalies and exceptions, adds explanations, and generates permitted reports.",
        False,
        [
            "hr.review_attendance",
            "hr.approve_exceptions",
            "duty.manage_assignments",
            "analytics.view_institutional",
            "analytics.view_scoped",
            "reports.export",
            "self.access",
        ],
    ),
    Role.DIRECTOR: (
        "Directorate Director / Unit Head",
        "Reviews attendance summaries, sections, and employees within assigned directorate or unit scope.",
        True,
        [
            "org.manage_operational_subdivisions",
            "duty.manage_assignments",
            "duty.submit_verification",
            "analytics.view_scoped",
            "reports.export",
            "self.access",
        ],
    ),
    Role.SECTION_MANAGER: (
        "Section Manager",
        "Views section attendance, manages operational teams, and submits verification explanations.",
        True,
        [
            "org.manage_operational_subdivisions",
            "schedules.manage_weekly_shifts",
            "duty.manage_assignments",
            "duty.submit_verification",
            "analytics.view_scoped",
            "reports.export",
            "self.access",
        ],
    ),
    Role.TEAM_LEAD: (
        "Team Lead",
        "Views team attendance, prepares authorized weekly shifts, and reports operational attendance issues.",
        True,
        [
            "schedules.manage_weekly_shifts",
            "duty.submit_verification",
            "analytics.view_scoped",
            "self.access",
        ],
    ),
    Role.SHIFT_COORDINATOR: (
        "Shift Coordinator",
        "Prepares, assigns, and publishes weekly shift schedules within authorized scope.",
        True,
        [
            "schedules.manage_weekly_shifts",
            "analytics.view_scoped",
            "reports.export",
            "self.access",
        ],
    ),
    Role.EMPLOYEE: (
        "Employee",
        "Views personal attendance, schedules, shifts, and submits leave or anomaly explanation requests.",
        False,
        [
            "self.access",
        ],
    ),
}


def ensure_rbac_seeded():
    perm_map = {}
    for code, name, module in DEFAULT_PERMISSIONS:
        perm, _ = SystemPermission.objects.update_or_create(
            code=code,
            defaults={"name": name, "module": module},
        )
        perm_map[code] = perm

    for role_code, (name, desc, req_scope, perm_codes) in ROLE_MATRIX.items():
        role, _ = Role.objects.update_or_create(
            code=role_code,
            defaults={
                "name": name,
                "description": desc,
                "is_system_role": True,
                "requires_org_scope": req_scope,
            },
        )
        role.permissions.set([perm_map[c] for c in perm_codes if c in perm_map])
