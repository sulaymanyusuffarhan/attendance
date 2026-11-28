"""
Schedule resolution, conflict detection, weekly copy, bulk assignment, and publishing services.
"""
from datetime import date, datetime, timedelta
from typing import Optional

from django.db import models, transaction
from django.utils import timezone

from apps.core.services import notify_users

from .models import (
    PublicHoliday,
    ScheduleAssignment,
    WeeklyShiftAssignment,
    WeeklyShiftPlan,
    WorkSchedule,
)


def detect_shift_conflicts(
    *,
    employee,
    shift_date: date,
    assignment_type: str,
    schedule: Optional[WorkSchedule],
) -> list[dict]:
    conflicts = []
    if assignment_type in {"REST_DAY", "WEEKLY_OFF"} or schedule is None:
        return conflicts

    # 1. Check previous day overnight turnaround
    prev_day = shift_date - timedelta(days=1)
    prev_assign = (
        WeeklyShiftAssignment.objects.filter(employee=employee, shift_date=prev_day)
        .select_related("schedule")
        .first()
    )
    if (
        prev_assign
        and prev_assign.schedule
        and prev_assign.schedule.crosses_midnight
        and prev_assign.assignment_type in {"SHIFT", "TEMP_CHANGE"}
    ):
        prev_end = prev_assign.schedule.end_time
        # Calculate rest hours between prev_end on shift_date and schedule.start_time on shift_date
        end_dt = datetime.combine(shift_date, prev_end)
        start_dt = datetime.combine(shift_date, schedule.start_time)
        rest_hours = (start_dt - end_dt).total_seconds() / 3600.0
        if rest_hours < 8.0:
            conflicts.append(
                {
                    "type": "OVERNIGHT_TURNAROUND_CONFLICT",
                    "severity": "HIGH" if rest_hours <= 0 else "MEDIUM",
                    "message": (
                        f"{employee.full_name} works overnight '{prev_assign.schedule.name}' ending {prev_end.strftime('%H:%M')} "
                        f"on {shift_date} and is being assigned '{schedule.name}' starting {schedule.start_time.strftime('%H:%M')} "
                        f"({max(0.0, round(rest_hours, 1))}h rest)."
                    ),
                }
            )

    # 2. Check next day if this schedule crosses midnight
    if schedule.crosses_midnight:
        next_day = shift_date + timedelta(days=1)
        next_assign = (
            WeeklyShiftAssignment.objects.filter(employee=employee, shift_date=next_day)
            .select_related("schedule")
            .first()
        )
        if (
            next_assign
            and next_assign.schedule
            and next_assign.assignment_type in {"SHIFT", "TEMP_CHANGE"}
        ):
            end_dt = datetime.combine(next_day, schedule.end_time)
            start_dt = datetime.combine(next_day, next_assign.schedule.start_time)
            rest_hours = (start_dt - end_dt).total_seconds() / 3600.0
            if rest_hours < 8.0:
                conflicts.append(
                    {
                        "type": "NEXT_DAY_TURNAROUND_CONFLICT",
                        "severity": "HIGH" if rest_hours <= 0 else "MEDIUM",
                        "message": (
                            f"Overnight shift '{schedule.name}' ends {schedule.end_time.strftime('%H:%M')} on {next_day}, "
                            f"conflicting with '{next_assign.schedule.name}' starting {next_assign.schedule.start_time.strftime('%H:%M')}."
                        ),
                    }
                )

    # 3. Check approved leave or official duty overlap if operations tables exist
    try:
        from apps.operations.models import LeaveRecord, OfficialDutyAssignment

        if LeaveRecord.objects.filter(
            employee=employee,
            status="APPROVED",
            start_date__lte=shift_date,
            end_date__gte=shift_date,
        ).exists():
            conflicts.append(
                {
                    "type": "APPROVED_LEAVE_CONFLICT",
                    "severity": "MEDIUM",
                    "message": f"{employee.full_name} has approved leave covering {shift_date}.",
                }
            )
        if OfficialDutyAssignment.objects.filter(
            employee=employee,
            status="APPROVED",
            start_date__lte=shift_date,
            end_date__gte=shift_date,
        ).exists():
            conflicts.append(
                {
                    "type": "OFFICIAL_DUTY_CONFLICT",
                    "severity": "MEDIUM",
                    "message": f"{employee.full_name} has an approved official duty assignment covering {shift_date}.",
                }
            )
    except Exception:
        pass

    return conflicts


@transaction.atomic
def upsert_weekly_shift_assignment(
    *,
    employee,
    shift_date: date,
    assignment_type: str,
    schedule: Optional[WorkSchedule] = None,
    plan: Optional[WeeklyShiftPlan] = None,
    notes: str = "",
    actor=None,
    is_published: Optional[bool] = None,
) -> WeeklyShiftAssignment:
    existing = WeeklyShiftAssignment.objects.filter(employee=employee, shift_date=shift_date).first()
    actor_name = actor.username if actor else "system"
    now_iso = timezone.now().isoformat()

    if existing:
        history = list(existing.change_log or [])
        history.append(
            {
                "timestamp": now_iso,
                "actor": actor_name,
                "previous_type": existing.assignment_type,
                "previous_schedule": existing.schedule.code if existing.schedule_id else None,
                "new_type": assignment_type,
                "new_schedule": schedule.code if schedule else None,
                "notes": notes,
            }
        )
        existing.assignment_type = assignment_type
        existing.schedule = None if assignment_type in {"REST_DAY", "WEEKLY_OFF"} else schedule
        if plan is not None:
            existing.plan = plan
        existing.notes = notes
        existing.revision_number += 1
        existing.change_log = history
        existing.updated_by = actor
        if is_published is not None:
            existing.is_published = is_published
        existing.save()

        if existing.is_published and employee.user_id:
            notify_users(
                [employee.user],
                title=f"Shift Assignment Updated ({shift_date})",
                message=(
                    f"Your shift for {shift_date} was updated to "
                    f"{existing.schedule.name if existing.schedule else existing.get_assignment_type_display()} by {actor_name}."
                ),
                category="SHIFT",
                link_path="/schedules",
            )
        return existing

    created = WeeklyShiftAssignment.objects.create(
        plan=plan,
        employee=employee,
        shift_date=shift_date,
        assignment_type=assignment_type,
        schedule=None if assignment_type in {"REST_DAY", "WEEKLY_OFF"} else schedule,
        is_published=bool(is_published) if is_published is not None else bool(plan and plan.status in {"PUBLISHED", "REVISED"}),
        notes=notes,
        revision_number=1,
        change_log=[
            {
                "timestamp": now_iso,
                "actor": actor_name,
                "action": "CREATED",
                "new_type": assignment_type,
                "new_schedule": schedule.code if schedule else None,
            }
        ],
        created_by=actor,
        updated_by=actor,
    )
    return created


def resolve_employee_schedule_for_date(employee, target_date: date) -> dict:
    """
    Deterministically resolves what schedule applies to `employee` on `target_date`.
    Priority:
      1. WeeklyShiftAssignment for (employee, target_date)
      2. PublicHoliday (for non-explicit-shift normal schedules)
      3. Effective-dated ScheduleAssignment covering target_date
      4. Employee.default_schedule
    Returns dict:
      {
        "day_type": "SCHEDULED" | "REST_DAY" | "PUBLIC_HOLIDAY" | "UNSCHEDULED",
        "schedule": WorkSchedule | None,
        "weekly_shift": WeeklyShiftAssignment | None,
        "holiday": PublicHoliday | None,
      }
    """
    holiday = (
        PublicHoliday.objects.filter(holiday_date=target_date)
        .filter(models.Q(office__isnull=True) | models.Q(office_id=employee.office_id))
        .first()
    )

    weekly = (
        WeeklyShiftAssignment.objects.filter(employee=employee, shift_date=target_date)
        .select_related("schedule")
        .first()
    )
    if weekly:
        if weekly.assignment_type in {"REST_DAY", "WEEKLY_OFF"}:
            return {
                "day_type": "REST_DAY",
                "schedule": None,
                "weekly_shift": weekly,
                "holiday": holiday,
            }
        if weekly.schedule:
            return {
                "day_type": "SCHEDULED",
                "schedule": weekly.schedule,
                "weekly_shift": weekly,
                "holiday": holiday,
            }

    eff_assign = (
        ScheduleAssignment.objects.filter(employee=employee, effective_from__lte=target_date)
        .filter(models.Q(effective_to__isnull=True) | models.Q(effective_to__gte=target_date))
        .select_related("schedule")
        .order_by("-effective_from", "-id")
        .first()
    )
    sched = eff_assign.schedule if eff_assign else employee.default_schedule

    if sched is None:
        return {
            "day_type": "PUBLIC_HOLIDAY" if holiday else "UNSCHEDULED",
            "schedule": None,
            "weekly_shift": None,
            "holiday": holiday,
        }

    if holiday and not sched.is_shift_template:
        return {
            "day_type": "PUBLIC_HOLIDAY",
            "schedule": sched,
            "weekly_shift": None,
            "holiday": holiday,
        }

    working_days = sched.working_days if sched.working_days else [0, 1, 2, 3, 4]
    if target_date.weekday() not in working_days:
        return {
            "day_type": "REST_DAY",
            "schedule": sched,
            "weekly_shift": None,
            "holiday": holiday,
        }

    return {
        "day_type": "SCHEDULED",
        "schedule": sched,
        "weekly_shift": None,
        "holiday": holiday,
    }
