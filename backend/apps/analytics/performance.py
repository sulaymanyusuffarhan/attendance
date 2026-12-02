"""
Flexible Date-Range Resolution & Deterministic Employee / Department Performance Analytics.

Respects TBC-AIHRMS institutional principles:
  - Rest days and public holidays without punches are neutral (never penalized).
  - Official duty, approved leave, and approved permissions count as authorized attendance.
  - Weekend / holiday biometric punches count positively toward presence and worked hours.
  - Incomplete biometric scans (e.g., identical check-in/out timestamps) are distinguished
    from unverified missing days (partial presence credit pending verification, never treated
    as proof of absenteeism).
"""
from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta
from typing import Any

from django.db.models import Count, Q, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone


def parse_iso_date_safe(raw: Any) -> date | None:
    if not raw:
        return None
    if isinstance(raw, date) and not isinstance(raw, datetime):
        return raw
    try:
        return datetime.strptime(str(raw).strip()[:10], "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return None


def resolve_date_window(
    query_params,
    default_year: int | None = None,
    default_month: int | None = None,
) -> tuple[date, date, int, int, dict[str, Any]]:
    """
    Resolves either an explicit [start_date, end_date] range or a calendar (year, month) window.
    Returns (start_date, end_date, year, month, date_range_meta).
    """
    today = timezone.localdate()
    yr = int(query_params.get("year") or default_year or today.year)
    mo = int(query_params.get("month") or default_month or today.month)
    mo = min(max(1, mo), 12)

    start_param = parse_iso_date_safe(query_params.get("start_date"))
    end_param = parse_iso_date_safe(query_params.get("end_date"))

    if start_param or end_param:
        if start_param and not end_param:
            _, last_d = calendar.monthrange(start_param.year, start_param.month)
            end_param = date(start_param.year, start_param.month, last_d)
        elif end_param and not start_param:
            start_param = date(end_param.year, end_param.month, 1)

        assert start_param is not None and end_param is not None
        if end_param < start_param:
            start_param, end_param = end_param, start_param

        # Cap single query span to 732 days (2 years) for safety
        if (end_param - start_param).days > 732:
            end_param = start_param + timedelta(days=732)

        yr = start_param.year
        mo = start_param.month
        mode = "range"
        label = f"{start_param.isoformat()} to {end_param.isoformat()}"
    else:
        _, last_d = calendar.monthrange(yr, mo)
        start_param = date(yr, mo, 1)
        end_param = date(yr, mo, last_d)
        mode = "month"
        label = f"{yr}-{mo:02d}"

    meta = {
        "mode": mode,
        "start_date": start_param.isoformat(),
        "end_date": end_param.isoformat(),
        "label": label,
        "days": (end_param - start_param).days + 1,
    }
    return start_param, end_param, yr, mo, meta


def aggregate_employee_daily_stats(daily_qs) -> dict[int, dict[str, int]]:
    """
    Executes a single SQL GROUP BY on AttendanceDailySummary and returns per-employee metric counts.
    Clears any existing ordering with .order_by() so Django groups strictly by employee_id.
    """
    rows = daily_qs.order_by().values("employee_id").annotate(
        total_days=Count("id"),
        rest_or_holiday_days=Count(
            "id", filter=Q(attendance_status__in=["REST_DAY", "PUBLIC_HOLIDAY"])
        ),
        on_time_days=Count(
            "id", filter=Q(attendance_status__in=["ON_TIME", "PRESENT"])
        ),
        late_days=Count(
            "id", filter=Q(attendance_status__in=["LATE", "LATE_AND_EARLY"])
        ),
        early_only_days=Count(
            "id", filter=Q(attendance_status="EARLY_DEPARTURE")
        ),
        early_departure_days=Count(
            "id", filter=Q(attendance_status__in=["EARLY_DEPARTURE", "LATE_AND_EARLY"])
        ),
        official_duty_days=Count(
            "id", filter=Q(attendance_status="OFFICIAL_DUTY")
        ),
        leave_days=Count(
            "id", filter=Q(attendance_status__in=["APPROVED_LEAVE", "APPROVED_PERMISSION"])
        ),
        incomplete_biometric_days=Count(
            "id",
            filter=Q(
                attendance_status__in=[
                    "IDENTICAL_TIMESTAMPS",
                    "MISSING_CHECK_IN",
                    "MISSING_CHECK_OUT",
                    "INCOMPLETE_RECORD",
                ]
            ),
        ),
        identical_timestamps=Count(
            "id", filter=Q(biometric_quality="IDENTICAL_TIMESTAMPS")
        ),
        complete_biometric_days=Count(
            "id", filter=Q(biometric_quality__in=["COMPLETE", "OVERNIGHT_PAIRED"])
        ),
        any_biometric_days=Count(
            "id",
            filter=~Q(biometric_quality__in=["NO_BIOMETRIC_RECORD", "NOT_APPLICABLE"]),
        ),
        unverified_absence_days=Count(
            "id",
            filter=Q(attendance_status__in=["NO_BIOMETRIC_RECORD", "PENDING_HR_VERIFICATION"]),
        ),
        pending_reviews=Count(
            "id",
            filter=Q(
                hr_review_status__in=[
                    "PENDING_HR_VERIFICATION",
                    "EXPLANATION_SUBMITTED",
                    "SUPERVISOR_VERIFIED",
                ]
            ),
        ),
        weekend_duty_days=Count(
            "id",
            filter=Q(secondary_flags__icontains="WEEKEND_DUTY")
            | Q(secondary_flags__icontains="HOLIDAY_DUTY"),
        ),
        worked_minutes=Coalesce(Sum("worked_minutes"), 0),
        late_minutes=Coalesce(Sum("late_minutes"), 0),
    )
    return {r["employee_id"]: r for r in rows}


EMPTY_COUNTS: dict[str, int] = {
    "total_days": 0,
    "rest_or_holiday_days": 0,
    "on_time_days": 0,
    "late_days": 0,
    "early_only_days": 0,
    "early_departure_days": 0,
    "official_duty_days": 0,
    "leave_days": 0,
    "incomplete_biometric_days": 0,
    "identical_timestamps": 0,
    "complete_biometric_days": 0,
    "any_biometric_days": 0,
    "unverified_absence_days": 0,
    "pending_reviews": 0,
    "weekend_duty_days": 0,
    "worked_minutes": 0,
    "late_minutes": 0,
}


def sum_metric_dicts(dicts: list[dict[str, int]]) -> dict[str, int]:
    merged = dict(EMPTY_COUNTS)
    for d in dicts:
        for k in EMPTY_COUNTS:
            merged[k] += int(d.get(k, 0) or 0)
    return merged


def compute_performance_metrics(raw: dict[str, int] | None) -> dict[str, Any]:
    """
    Computes deterministic, explainable Attendance, Punctuality, Biometric Completion,
    and Composite Performance Score (0.0 – 100.0) plus tier and attention reasons.
    """
    st = {k: int((raw or {}).get(k, 0) or 0) for k in EMPTY_COUNTS}
    actionable_days = max(0, st["total_days"] - st["rest_or_holiday_days"])
    accounted_days = (
        st["on_time_days"]
        + st["late_days"]
        + st["early_only_days"]
        + st["official_duty_days"]
        + st["leave_days"]
    )
    worked_hours = round(st["worked_minutes"] / 60.0, 1)

    if actionable_days == 0:
        return {
            **st,
            "actionable_days": 0,
            "accounted_days": 0,
            "worked_hours": worked_hours,
            "has_evaluated_activity": False,
            "attendance_rate": 0.0,
            "punctuality_rate": 0.0,
            "biometric_completion_rate": 0.0,
            "performance_score": 0.0,
            "performance_tier": "NO_ACTIVITY",
            "attention_reasons": [],
        }

    attendance_rate = round(min(100.0, (accounted_days / actionable_days) * 100.0), 1)
    effective_attendance = min(
        100.0,
        ((accounted_days + 0.70 * st["incomplete_biometric_days"]) / actionable_days) * 100.0,
    )

    attended_work_days = (
        st["on_time_days"] + st["late_days"] + st["early_only_days"] + st["official_duty_days"]
    )
    if attended_work_days > 0:
        punctuality_rate = round(
            min(100.0, ((st["on_time_days"] + st["official_duty_days"]) / attended_work_days) * 100.0),
            1,
        )
    elif st["leave_days"] > 0 and st["unverified_absence_days"] == 0:
        punctuality_rate = 100.0
    else:
        punctuality_rate = 0.0

    if st["any_biometric_days"] > 0:
        biometric_completion_rate = round(
            min(100.0, (st["complete_biometric_days"] / st["any_biometric_days"]) * 100.0),
            1,
        )
    elif (st["official_duty_days"] + st["leave_days"]) >= actionable_days:
        biometric_completion_rate = 100.0
    else:
        biometric_completion_rate = 0.0

    weekend_bonus = round(min(3.0, st["weekend_duty_days"] * 0.75), 2)
    lateness_penalty = round(min(5.0, st["late_minutes"] / 60.0), 2)
    attendance_component = round(0.55 * effective_attendance, 2)
    punctuality_component = round(0.30 * punctuality_rate, 2)
    completion_component = round(0.15 * biometric_completion_rate, 2)
    raw_score = (
        0.55 * effective_attendance
        + 0.30 * punctuality_rate
        + 0.15 * biometric_completion_rate
        + (min(3.0, st["weekend_duty_days"] * 0.75))
        - (min(5.0, st["late_minutes"] / 60.0))
    )
    performance_score = round(min(100.0, max(0.0, raw_score)), 1)

    reasons: list[str] = []
    if st["unverified_absence_days"] > 0:
        reasons.append(f"{st['unverified_absence_days']} unverified missing biometric day(s)")
    if st["late_days"] > 0:
        reasons.append(f"{st['late_days']} late arrival(s) ({st['late_minutes']} mins)")
    if st["early_departure_days"] > 0:
        reasons.append(f"{st['early_departure_days']} early departure(s)")
    if st["incomplete_biometric_days"] > 0:
        reasons.append(f"{st['incomplete_biometric_days']} incomplete scan(s) pending verification")

    unverified_ratio = st["unverified_absence_days"] / actionable_days
    late_ratio = st["late_days"] / max(1, attended_work_days)

    if performance_score < 70.0 or unverified_ratio >= 0.20 or (st["late_days"] >= 4 and late_ratio >= 0.35):
        tier = "UNDERPERFORMING"
    elif performance_score >= 85.0:
        tier = "EXCELLENT"
    else:
        tier = "SATISFACTORY"

    return {
        **st,
        "actionable_days": actionable_days,
        "accounted_days": accounted_days,
        "attended_work_days": attended_work_days,
        "effective_attendance_rate": round(effective_attendance, 1),
        "worked_hours": worked_hours,
        "has_evaluated_activity": True,
        "attendance_rate": attendance_rate,
        "punctuality_rate": punctuality_rate,
        "biometric_completion_rate": biometric_completion_rate,
        "performance_score": performance_score,
        "performance_tier": tier,
        "attention_reasons": reasons,
        "formula_breakdown": {
            "effective_attendance_rate": round(effective_attendance, 1),
            "attendance_component": attendance_component,
            "punctuality_component": punctuality_component,
            "completion_component": completion_component,
            "weekend_bonus": weekend_bonus,
            "lateness_penalty": lateness_penalty,
        },
    }


def employee_descending_sort_key(rec: dict[str, Any]) -> tuple:
    """
    Sorts active evaluated employees descending from Best Performing -> Lowest Performing,
    followed by staff with zero evaluated activity in the selected window.
    """
    return (
        1 if rec.get("has_evaluated_activity") else 0,
        float(rec.get("performance_score", 0.0)),
        float(rec.get("attendance_rate", 0.0)),
        float(rec.get("punctuality_rate", 0.0)),
        int(rec.get("on_time_days", 0)),
        int(rec.get("worked_minutes", 0)),
        -int(rec.get("unverified_absence_days", 0)),
        -int(rec.get("late_minutes", 0)),
    )


def employee_underperforming_sort_key(rec: dict[str, Any]) -> tuple:
    """
    Sorts evaluated employees from most critical underperformance first (lowest score,
    most unverified absences, most late minutes).
    """
    return (
        float(rec.get("performance_score", 0.0)),
        -int(rec.get("unverified_absence_days", 0)),
        -int(rec.get("late_days", 0)),
        -int(rec.get("late_minutes", 0)),
        float(rec.get("attendance_rate", 0.0)),
    )
