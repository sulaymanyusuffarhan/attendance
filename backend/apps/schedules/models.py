"""
Working Schedules (Templates A/B/C/D + custom), Effective-Dated Schedule Assignments,
Weekly Shift Plans, Weekly Shift Assignments with Revision History, and Public Holidays.
"""
from datetime import date, time, timedelta
from typing import Optional

from django.db import models
from django.utils import timezone


class WorkSchedule(models.Model):
    CATEGORY_CHOICES = [
        ("NORMAL_OFFICE", "Normal Office Hours"),
        ("SHIFT_MORNING", "Morning Shift"),
        ("SHIFT_AFTERNOON", "Afternoon / Evening Shift"),
        ("SHIFT_NIGHT", "Night Shift (Crosses Midnight)"),
        ("CUSTOM", "Custom Institutional Schedule"),
    ]

    code = models.CharField(max_length=32, unique=True, db_index=True)
    name = models.CharField(max_length=120)
    category = models.CharField(max_length=30, choices=CATEGORY_CHOICES, default="NORMAL_OFFICE")
    earliest_arrival = models.TimeField(null=True, blank=True)
    start_time = models.TimeField()
    end_time = models.TimeField()
    grace_minutes = models.PositiveIntegerField(
        default=15,
        help_text="Configurable arrival grace period in minutes after start_time.",
    )
    early_departure_grace_minutes = models.PositiveIntegerField(default=0)
    crosses_midnight = models.BooleanField(
        default=False,
        help_text="True when shift starts on Day N and ends on Day N+1 morning (e.g., 22:00-06:00).",
    )
    working_days = models.JSONField(
        default=list,
        help_text="ISO weekday integers [0=Mon .. 6=Sun] for standard recurring schedules.",
    )
    is_shift_template = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    description = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "schedules"
        ordering = ["code"]

    def __str__(self) -> str:
        return f"{self.code}: {self.name} ({self.start_time.strftime('%H:%M')}-{self.end_time.strftime('%H:%M')})"


class ScheduleAssignment(models.Model):
    employee = models.ForeignKey(
        "organization.Employee",
        on_delete=models.CASCADE,
        related_name="schedule_assignments",
    )
    schedule = models.ForeignKey(
        WorkSchedule,
        on_delete=models.PROTECT,
        related_name="employee_assignments",
    )
    effective_from = models.DateField(db_index=True)
    effective_to = models.DateField(null=True, blank=True, db_index=True)
    reason = models.CharField(max_length=255, blank=True, default="")
    assigned_by = models.ForeignKey(
        "core.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_schedule_assignments",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "schedule_assignments"
        ordering = ["-effective_from", "-id"]
        indexes = [
            models.Index(fields=["employee", "effective_from", "effective_to"]),
        ]

    @classmethod
    def assign_schedule(
        cls,
        *,
        employee,
        schedule: WorkSchedule,
        effective_from: date,
        actor=None,
        reason: str = "Schedule assignment update",
    ) -> "ScheduleAssignment":
        """
        Assigns a schedule effective from `effective_from` without retrospectively modifying
        prior days' assignments.
        """
        overlapping = cls.objects.filter(employee=employee).filter(
            models.Q(effective_to__isnull=True) | models.Q(effective_to__gte=effective_from)
        )
        for rec in overlapping:
            if rec.effective_from >= effective_from:
                rec.effective_to = rec.effective_from
                if rec.schedule_id == schedule.id and rec.effective_from == effective_from:
                    return rec
                rec.delete()
            else:
                rec.effective_to = effective_from - timedelta(days=1)
                rec.save(update_fields=["effective_to"])

        employee.default_schedule = schedule
        employee.save(update_fields=["default_schedule", "updated_at"])
        return cls.objects.create(
            employee=employee,
            schedule=schedule,
            effective_from=effective_from,
            reason=reason,
            assigned_by=actor,
        )


class WeeklyShiftPlan(models.Model):
    STATUS_CHOICES = [
        ("DRAFT", "Draft"),
        ("PENDING_APPROVAL", "Submitted for Approval"),
        ("PUBLISHED", "Published"),
        ("REVISED", "Revised & Republished"),
    ]

    organizational_unit = models.ForeignKey(
        "organization.OrganizationalUnit",
        on_delete=models.CASCADE,
        related_name="weekly_shift_plans",
    )
    week_start_date = models.DateField(
        db_index=True,
        help_text="Monday start date of the 7-day shift week.",
    )
    week_end_date = models.DateField()
    status = models.CharField(max_length=25, choices=STATUS_CHOICES, default="DRAFT", db_index=True)
    revision_number = models.PositiveIntegerField(default=1)
    notes = models.TextField(blank=True, default="")
    revision_history = models.JSONField(default=list, blank=True)
    created_by = models.ForeignKey(
        "core.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_shift_plans",
    )
    published_by = models.ForeignKey(
        "core.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="published_shift_plans",
    )
    published_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "weekly_shift_plans"
        unique_together = [("organizational_unit", "week_start_date")]
        ordering = ["-week_start_date", "organizational_unit__name"]

    def save(self, *args, **kwargs):
        if self.week_start_date and not self.week_end_date:
            self.week_end_date = self.week_start_date + timedelta(days=6)
        super().save(*args, **kwargs)


class WeeklyShiftAssignment(models.Model):
    TYPE_CHOICES = [
        ("SHIFT", "Scheduled Shift"),
        ("REST_DAY", "Rest Day"),
        ("WEEKLY_OFF", "Weekly Off Day"),
        ("TEMP_CHANGE", "Temporary Shift Change"),
    ]

    plan = models.ForeignKey(
        WeeklyShiftPlan,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assignments",
    )
    employee = models.ForeignKey(
        "organization.Employee",
        on_delete=models.CASCADE,
        related_name="weekly_shift_assignments",
    )
    shift_date = models.DateField(db_index=True)
    assignment_type = models.CharField(max_length=25, choices=TYPE_CHOICES, default="SHIFT")
    schedule = models.ForeignKey(
        WorkSchedule,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="weekly_shift_usages",
    )
    is_published = models.BooleanField(default=False, db_index=True)
    notes = models.CharField(max_length=255, blank=True, default="")
    revision_number = models.PositiveIntegerField(default=1)
    change_log = models.JSONField(default=list, blank=True)
    created_by = models.ForeignKey(
        "core.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_weekly_assignments",
    )
    updated_by = models.ForeignKey(
        "core.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="updated_weekly_assignments",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "weekly_shift_assignments"
        unique_together = [("employee", "shift_date")]
        ordering = ["shift_date", "employee__personnel_no"]
        indexes = [
            models.Index(fields=["employee", "shift_date", "is_published"]),
        ]


class PublicHoliday(models.Model):
    name = models.CharField(max_length=150)
    holiday_date = models.DateField(db_index=True)
    office = models.ForeignKey(
        "core.Office",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="holidays",
        help_text="Null means nationwide / all TBC offices.",
    )
    is_recurring_annual = models.BooleanField(default=False)
    description = models.CharField(max_length=255, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "holidays"
        ordering = ["holiday_date"]

    def __str__(self) -> str:
        return f"{self.name} ({self.holiday_date})"


def seed_default_schedules_and_holidays():
    templates = [
        {
            "code": "SCHED_A",
            "name": "Schedule A: Morning Shift",
            "category": "SHIFT_MORNING",
            "earliest_arrival": time(5, 15),
            "start_time": time(6, 0),
            "end_time": time(14, 0),
            "grace_minutes": 10,
            "crosses_midnight": False,
            "working_days": [0, 1, 2, 3, 4, 5, 6],
            "is_shift_template": True,
            "description": "TBC Morning broadcast & technical shift (06:00 – 14:00).",
        },
        {
            "code": "SCHED_B",
            "name": "Schedule B: Afternoon / Evening Shift",
            "category": "SHIFT_AFTERNOON",
            "earliest_arrival": time(13, 15),
            "start_time": time(14, 0),
            "end_time": time(23, 0),
            "grace_minutes": 10,
            "crosses_midnight": False,
            "working_days": [0, 1, 2, 3, 4, 5, 6],
            "is_shift_template": True,
            "description": "TBC Afternoon/Evening broadcast & studio shift (14:00 – 23:00).",
        },
        {
            "code": "SCHED_C",
            "name": "Schedule C: Night Shift",
            "category": "SHIFT_NIGHT",
            "earliest_arrival": time(21, 15),
            "start_time": time(22, 0),
            "end_time": time(6, 0),
            "grace_minutes": 10,
            "crosses_midnight": True,
            "working_days": [0, 1, 2, 3, 4, 5, 6],
            "is_shift_template": True,
            "description": "TBC Overnight transmission & master control shift (22:00 – 06:00 next day).",
        },
        {
            "code": "SCHED_D",
            "name": "Schedule D: Normal Office Schedule (Mon–Fri)",
            "category": "NORMAL_OFFICE",
            "earliest_arrival": time(7, 30),
            "start_time": time(8, 0),
            "end_time": time(17, 0),
            "grace_minutes": 15,
            "crosses_midnight": False,
            "working_days": [0, 1, 2, 3, 4],
            "is_shift_template": False,
            "description": "Standard Monday–Friday TBC office hours (Earliest 07:30, Reporting 08:00, Departure 17:00).",
        },
        {
            "code": "SCHED_E",
            "name": "Schedule E: Mon–Sat Operational Schedule",
            "category": "NORMAL_OFFICE",
            "earliest_arrival": time(7, 30),
            "start_time": time(8, 0),
            "end_time": time(17, 0),
            "grace_minutes": 15,
            "crosses_midnight": False,
            "working_days": [0, 1, 2, 3, 4, 5],
            "is_shift_template": False,
            "description": "Monday–Saturday working schedule (Sunday rest day).",
        },
        {
            "code": "SCHED_F",
            "name": "Schedule F: Mon–Fri & Sun Operational Schedule",
            "category": "NORMAL_OFFICE",
            "earliest_arrival": time(7, 30),
            "start_time": time(8, 0),
            "end_time": time(17, 0),
            "grace_minutes": 15,
            "crosses_midnight": False,
            "working_days": [0, 1, 2, 3, 4, 6],
            "is_shift_template": False,
            "description": "Monday–Friday plus Sunday working schedule (Saturday rest day).",
        },
        {
            "code": "SCHED_G",
            "name": "Schedule G: 7-Day Continuous Schedule (Mon–Sun)",
            "category": "NORMAL_OFFICE",
            "earliest_arrival": time(7, 30),
            "start_time": time(8, 0),
            "end_time": time(17, 0),
            "grace_minutes": 15,
            "crosses_midnight": False,
            "working_days": [0, 1, 2, 3, 4, 5, 6],
            "is_shift_template": False,
            "description": "Full 7-day Monday–Sunday operational schedule (rest days assigned via weekly roster).",
        },
    ]
    out = {}
    for spec in templates:
        sched, _ = WorkSchedule.objects.get_or_create(code=spec["code"], defaults=spec)
        out[spec["code"]] = sched

    holidays_2026 = [
        (date(2026, 1, 1), "New Year's Day"),
        (date(2026, 1, 12), "Zanzibar Revolution Day"),
        (date(2026, 4, 7), "Sheikh Abeid Amani Karume Day"),
        (date(2026, 4, 26), "Union Day"),
        (date(2026, 5, 1), "Workers' Day"),
        (date(2026, 7, 7), "Saba Saba (Dar es Salaam International Trade Fair Day)"),
        (date(2026, 8, 8), "Nane Nane (Farmers' Day)"),
        (date(2026, 10, 14), "Mwalimu Nyerere Day"),
        (date(2026, 12, 9), "Independence and Republic Day"),
        (date(2026, 12, 25), "Christmas Day"),
        (date(2026, 12, 26), "Boxing Day"),
    ]
    for h_date, h_name in holidays_2026:
        PublicHoliday.objects.get_or_create(
            holiday_date=h_date,
            office=None,
            defaults={"name": h_name, "is_recurring_annual": True},
        )
    return out
