"""
Deterministic TBC Attendance Calculation & Anomaly Detection Engine.
Strictly rule-based, auditable, and transparent — never uses AI/probabilistic inference
to compute employee attendance or disciplinary status.
"""
from datetime import date, datetime, time, timedelta
from typing import Optional

from django.db import models, transaction

from apps.biometrics.models import ExtractedAttendanceRecord, UploadedReport
from apps.core.services import get_setting_value, notify_users
from apps.organization.models import Employee, EmployeeAssignment
from apps.schedules.services import resolve_employee_schedule_for_date

from .models import (
    AttendanceAnomaly,
    AttendanceDailySummary,
    AttendanceExceptionRequest,
    LeaveRecord,
    OfficialDutyAssignment,
)


def _minutes_between(d_start: date, t_start: time, d_end: date, t_end: time) -> int:
    dt1 = datetime.combine(d_start, t_start)
    dt2 = datetime.combine(d_end, t_end)
    return max(0, int((dt2 - dt1).total_seconds() // 60))


def _resolve_historical_assignment(emp: Employee, target_date: date):
    hist = (
        EmployeeAssignment.objects.filter(employee=emp, effective_from__lte=target_date)
        .filter(models.Q(effective_to__isnull=True) | models.Q(effective_to__gte=target_date))
        .select_related("office", "organizational_unit")
        .order_by("-effective_from", "-id")
        .first()
    )
    if hist:
        return hist.office, hist.organizational_unit
    return emp.office, emp.primary_unit


@transaction.atomic
def recalculate_attendance_for_period(
    *,
    start_date: date,
    end_date: date,
    employees: Optional[list[Employee]] = None,
    source_report: Optional[UploadedReport] = None,
) -> dict:
    if not start_date or not end_date or end_date < start_date:
        return {"evaluated_days": 0, "employees_evaluated": 0}

    target_employees = (
        employees
        if employees is not None
        else list(
            Employee.objects.filter(employment_status__in=["ACTIVE", "ON_LEAVE", "SECONDED"]).select_related(
                "office", "primary_unit", "default_schedule", "user"
            )
        )
    )
    emp_ids = [e.id for e in target_employees]
    if not emp_ids:
        return {"evaluated_days": 0, "employees_evaluated": 0}

    # Preload biometric records from start_date through end_date + 1 day (needed for overnight shift checkout pairing!)
    bio_qs = ExtractedAttendanceRecord.objects.filter(
        matched_employee_id__in=emp_ids,
        attendance_date__gte=start_date - timedelta(days=1),
        attendance_date__lte=end_date + timedelta(days=1),
        is_duplicate=False,
    ).order_by("id")

    bio_map: dict[tuple[int, date], ExtractedAttendanceRecord] = {}
    for rec in bio_qs:
        bio_map.setdefault((rec.matched_employee_id, rec.attendance_date), rec)

    # Preload approved Official Duty, Leave, and Exception Requests overlapping [start_date, end_date]
    duties = list(
        OfficialDutyAssignment.objects.filter(
            employee_id__in=emp_ids,
            status="APPROVED",
            start_date__lte=end_date,
            end_date__gte=start_date,
        )
    )
    leaves = list(
        LeaveRecord.objects.filter(
            employee_id__in=emp_ids,
            status="APPROVED",
            start_date__lte=end_date,
            end_date__gte=start_date,
        )
    )
    exceptions_all = list(
        AttendanceExceptionRequest.objects.filter(
            employee_id__in=emp_ids,
            start_date__lte=end_date,
            end_date__gte=start_date,
        ).exclude(status__in=["DRAFT", "CANCELLED", "REJECTED"])
    )

    duties_by_emp: dict[int, list[OfficialDutyAssignment]] = {}
    for d in duties:
        duties_by_emp.setdefault(d.employee_id, []).append(d)

    leaves_by_emp: dict[int, list[LeaveRecord]] = {}
    for lv in leaves:
        leaves_by_emp.setdefault(lv.employee_id, []).append(lv)

    exceptions_by_emp: dict[int, list[AttendanceExceptionRequest]] = {}
    for ex in exceptions_all:
        exceptions_by_emp.setdefault(ex.employee_id, []).append(ex)

    # Track morning punches consumed by a previous night's overnight shift
    consumed_morning_punches: set[tuple[int, date]] = set()
    evaluated_count = 0
    status_counts: dict[str, int] = {}
    repeated_threshold = int(get_setting_value("repeated_anomaly_threshold", 3))

    for emp in target_employees:
        # Clear non-resolved auto-detected employee daily anomalies in window before re-evaluating
        AttendanceAnomaly.objects.filter(
            employee=emp,
            anomaly_date__gte=start_date,
            anomaly_date__lte=end_date,
            anomaly_type__in=[
                "IDENTICAL_TIMESTAMPS",
                "MISSING_CHECK_IN",
                "MISSING_CHECK_OUT",
                "MISSING_BIOMETRIC_RECORD",
                "IMPOSSIBLE_TIME_SEQUENCE",
                "MISSING_SCHEDULE",
                "OVERNIGHT_INCONSISTENCY",
                "REPEATED_ANOMALY",
            ],
        ).exclude(status="RESOLVED").delete()

        # Check if start_date - 1 was an overnight shift for this employee that consumed start_date's morning punch
        prev_day = start_date - timedelta(days=1)
        prev_sched_info = resolve_employee_schedule_for_date(emp, prev_day)
        if prev_sched_info["schedule"] and prev_sched_info["schedule"].crosses_midnight:
            d0_bio = bio_map.get((emp.id, start_date))
            if d0_bio and d0_bio.first_check_in and d0_bio.first_check_in <= time(11, 0):
                consumed_morning_punches.add((emp.id, start_date))

        cursor = start_date
        emp_unresolved_anomalies = 0
        while cursor <= end_date:
            office_on_day, unit_on_day = _resolve_historical_assignment(emp, cursor)
            sched_info = resolve_employee_schedule_for_date(emp, cursor)
            day_type = sched_info["day_type"]
            schedule = sched_info["schedule"]
            is_overnight = bool(schedule and schedule.crosses_midnight)

            raw_bio = bio_map.get((emp.id, cursor))
            cin: Optional[time] = raw_bio.first_check_in if raw_bio else None
            cout: Optional[time] = raw_bio.last_check_out if raw_bio else None
            paired_next_day = False

            # Handle morning punch already paired to yesterday's overnight shift
            if (emp.id, cursor) in consumed_morning_punches and raw_bio:
                if cin and cout and cin == cout and cin <= time(11, 0):
                    cin, cout = None, None
                elif cin and cin <= time(11, 0) and cout and cout >= time(13, 0):
                    # Morning exit belonged to previous night; afternoon/evening scan belongs to today!
                    cin = cout
                    cout = None

            # Overnight shift pairing (e.g., 22:00 Day N -> 06:00 Day N+1)
            if is_overnight and day_type == "SCHEDULED":
                evening_in = None
                if cin and cin >= time(16, 0):
                    evening_in = cin
                elif cout and cout >= time(16, 0):
                    evening_in = cout

                next_day = cursor + timedelta(days=1)
                next_bio = bio_map.get((emp.id, next_day))
                morning_out = None
                if next_bio:
                    if next_bio.first_check_in and next_bio.first_check_in <= time(11, 0):
                        morning_out = next_bio.first_check_in
                    elif next_bio.last_check_out and next_bio.last_check_out <= time(11, 0):
                        morning_out = next_bio.last_check_out

                cin = evening_in
                if morning_out is not None:
                    cout = morning_out
                    paired_next_day = True
                    consumed_morning_punches.add((emp.id, next_day))
                else:
                    cout = None

            # Match approved duty / leave / exception
            active_duty = next(
                (
                    d
                    for d in duties_by_emp.get(emp.id, [])
                    if d.start_date <= cursor <= d.effective_end_date()
                ),
                None,
            )
            active_leave = next(
                (
                    lv
                    for lv in leaves_by_emp.get(emp.id, [])
                    if lv.start_date <= cursor <= lv.effective_end_date()
                ),
                None,
            )
            approved_exc = next(
                (
                    ex
                    for ex in exceptions_by_emp.get(emp.id, [])
                    if ex.status == "APPROVED" and ex.start_date <= cursor <= ex.effective_end_date()
                ),
                None,
            )
            pending_exc = next(
                (
                    ex
                    for ex in exceptions_by_emp.get(emp.id, [])
                    if ex.status in {"SUBMITTED", "PENDING_REVIEW", "ADDITIONAL_INFO_REQUIRED"}
                    and ex.start_date <= cursor <= ex.effective_end_date()
                ),
                None,
            )

            late_mins = 0
            early_mins = 0
            worked_mins = 0
            secondary_flags: list[str] = []
            anomaly_to_create: Optional[dict] = None

            # Evaluate raw biometric quality independently first
            if cin is None and cout is None:
                bio_quality = "NOT_APPLICABLE" if day_type in {"REST_DAY", "PUBLIC_HOLIDAY"} else "NO_BIOMETRIC_RECORD"
            elif not is_overnight and cin == cout:
                bio_quality = "IDENTICAL_TIMESTAMPS"
            elif cin is None and cout is not None:
                bio_quality = "MISSING_CHECK_IN"
            elif cin is not None and cout is None:
                bio_quality = "MISSING_CHECK_OUT"
            elif not is_overnight and cout < cin:
                bio_quality = "INCONSISTENT_SEQUENCE"
            else:
                bio_quality = "OVERNIGHT_PAIRED" if is_overnight else "COMPLETE"

            # Rule Precedence:
            # 1. Approved Official Duty (preserving biometric evidence if recorded!)
            if active_duty:
                att_status = "OFFICIAL_DUTY"
                review_status = "VERIFIED_RESOLVED"
                if cin and cout and (is_overnight or cout > cin):
                    worked_mins = _minutes_between(
                        cursor, cin, cursor + timedelta(days=1 if is_overnight else 0), cout
                    )
            # 2. Approved Leave Record
            elif active_leave:
                att_status = (
                    "APPROVED_PERMISSION"
                    if active_leave.leave_type == "PERSONAL_PERMISSION"
                    else "APPROVED_LEAVE"
                )
                review_status = "VERIFIED_RESOLVED"
            # 3. Approved Attendance Exception / Explanation
            elif approved_exc:
                if approved_exc.reason_category in {"OFFICIAL_DUTY", "TRAVEL"}:
                    att_status = "OFFICIAL_DUTY"
                elif approved_exc.reason_category in {"ANNUAL_LEAVE", "SICK_LEAVE", "COMPASSIONATE_LEAVE", "TRAINING"}:
                    att_status = "APPROVED_LEAVE"
                elif approved_exc.reason_category == "PERSONAL_PERMISSION":
                    att_status = "APPROVED_PERMISSION"
                else:
                    att_status = "PRESENT"
                    secondary_flags.append(f"RESOLVED_{approved_exc.reason_category}")
                review_status = "VERIFIED_RESOLVED"
            # 4. Public Holiday or Scheduled Rest Day
            elif day_type == "PUBLIC_HOLIDAY":
                att_status = "PUBLIC_HOLIDAY"
                review_status = "NOT_REQUIRED"
            elif day_type == "REST_DAY":
                att_status = "REST_DAY"
                review_status = "NOT_REQUIRED"
            elif day_type == "UNSCHEDULED":
                att_status = "PENDING_HR_VERIFICATION"
                review_status = "PENDING_HR_VERIFICATION"
                anomaly_to_create = {
                    "anomaly_type": "MISSING_SCHEDULE",
                    "severity": "MEDIUM",
                    "description": f"{emp.full_name} ({emp.personnel_no}) has no assigned work schedule on {cursor}.",
                }
            # 5. Scheduled Working Day Evaluation
            else:
                pending_rev = (
                    "SUPERVISOR_VERIFIED"
                    if (pending_exc and pending_exc.supervisor_verified_by_id)
                    else ("EXPLANATION_SUBMITTED" if pending_exc else "PENDING_HR_VERIFICATION")
                )

                if cin is None and cout is None:
                    att_status = "NO_BIOMETRIC_RECORD"
                    review_status = pending_rev
                    anomaly_to_create = {
                        "anomaly_type": "MISSING_BIOMETRIC_RECORD",
                        "severity": "MEDIUM",
                        "description": (
                            f"No biometric check-in/out found for {emp.full_name} ({emp.personnel_no}) "
                            f"on scheduled working day {cursor} ({schedule.name}). Requires verification before classifying absence."
                        ),
                    }
                elif not is_overnight and cin == cout:
                    att_status = "IDENTICAL_TIMESTAMPS"
                    review_status = pending_rev
                    anomaly_to_create = {
                        "anomaly_type": "IDENTICAL_TIMESTAMPS",
                        "severity": "MEDIUM",
                        "description": (
                            f"IDENTICAL TIMESTAMPS – REQUIRES VERIFICATION: First Check In and Last Check Out "
                            f"are both {cin.strftime('%H:%M')} on {cursor}. Data-quality anomaly (single scan / device mode / missed departure), not proof of absenteeism."
                        ),
                    }
                elif cin is None and cout is not None:
                    att_status = "MISSING_CHECK_IN"
                    review_status = pending_rev
                    anomaly_to_create = {
                        "anomaly_type": "MISSING_CHECK_IN",
                        "severity": "LOW",
                        "description": f"Check-out ({cout.strftime('%H:%M')}) recorded without check-in on {cursor}.",
                    }
                elif cin is not None and cout is None:
                    att_status = "MISSING_CHECK_OUT"
                    review_status = pending_rev
                    anomaly_to_create = {
                        "anomaly_type": "OVERNIGHT_INCONSISTENCY" if is_overnight else "MISSING_CHECK_OUT",
                        "severity": "MEDIUM" if is_overnight else "LOW",
                        "description": (
                            f"Overnight shift check-in ({cin.strftime('%H:%M')}) on {cursor} has no paired next-morning check-out."
                            if is_overnight
                            else f"Check-in ({cin.strftime('%H:%M')}) recorded without check-out on {cursor}."
                        ),
                    }
                elif not is_overnight and cout < cin:
                    att_status = "INCOMPLETE_RECORD"
                    review_status = pending_rev
                    anomaly_to_create = {
                        "anomaly_type": "IMPOSSIBLE_TIME_SEQUENCE",
                        "severity": "HIGH",
                        "description": (
                            f"Impossible time sequence on non-overnight schedule ({cin.strftime('%H:%M')} -> {cout.strftime('%H:%M')})."
                        ),
                    }
                else:
                    end_day = cursor + timedelta(days=1) if is_overnight else cursor
                    worked_mins = _minutes_between(cursor, cin, end_day, cout)

                    sched_start_dt = datetime.combine(cursor, schedule.start_time)
                    grace_cutoff = sched_start_dt + timedelta(minutes=schedule.grace_minutes)
                    actual_in_dt = datetime.combine(cursor, cin)
                    if actual_in_dt > grace_cutoff:
                        late_mins = int((actual_in_dt - sched_start_dt).total_seconds() // 60)

                    sched_end_dt = datetime.combine(end_day, schedule.end_time)
                    early_cutoff = sched_end_dt - timedelta(minutes=schedule.early_departure_grace_minutes)
                    actual_out_dt = datetime.combine(end_day, cout)
                    if actual_out_dt < early_cutoff:
                        early_mins = int((sched_end_dt - actual_out_dt).total_seconds() // 60)

                    if late_mins > 0 and early_mins > 0:
                        att_status = "LATE"
                        secondary_flags = ["LATE", "EARLY_DEPARTURE"]
                    elif late_mins > 0:
                        att_status = "LATE"
                        secondary_flags = ["LATE"]
                    elif early_mins > 0:
                        att_status = "EARLY_DEPARTURE"
                        secondary_flags = ["EARLY_DEPARTURE"]
                    else:
                        att_status = "ON_TIME"

                    review_status = "EXPLANATION_SUBMITTED" if pending_exc else "NOT_REQUIRED"

            trace = {
                "day_type": day_type,
                "schedule_code": schedule.code if schedule else None,
                "grace_minutes": schedule.grace_minutes if schedule else None,
                "paired_next_day_checkout": paired_next_day,
                "official_duty_id": active_duty.id if active_duty else None,
                "leave_record_id": active_leave.id if active_leave else None,
                "approved_exception_id": approved_exc.id if approved_exc else None,
                "pending_exception_id": pending_exc.id if pending_exc else None,
            }

            summary_obj, _ = AttendanceDailySummary.objects.update_or_create(
                employee=emp,
                attendance_date=cursor,
                defaults={
                    "office": office_on_day,
                    "organizational_unit": unit_on_day,
                    "assigned_schedule": schedule,
                    "scheduled_start": schedule.start_time if schedule else None,
                    "scheduled_end": schedule.end_time if schedule else None,
                    "is_overnight_shift": is_overnight,
                    "first_check_in": cin,
                    "last_check_out": cout,
                    "paired_next_day_checkout": paired_next_day,
                    "attendance_status": att_status,
                    "secondary_flags": secondary_flags,
                    "biometric_quality": bio_quality,
                    "hr_review_status": review_status,
                    "late_minutes": late_mins,
                    "early_departure_minutes": early_mins,
                    "worked_minutes": worked_mins,
                    "official_duty": active_duty,
                    "leave_record": active_leave,
                    "approved_exception": approved_exc,
                    "calculation_trace": trace,
                },
            )

            status_counts[att_status] = status_counts.get(att_status, 0) + 1
            evaluated_count += 1

            if anomaly_to_create:
                emp_unresolved_anomalies += 1
                AttendanceAnomaly.objects.create(
                    employee=emp,
                    daily_summary=summary_obj,
                    source_report=source_report,
                    personnel_no=emp.personnel_no,
                    anomaly_date=cursor,
                    anomaly_type=anomaly_to_create["anomaly_type"],
                    severity=anomaly_to_create["severity"],
                    status="EXPLANATION_SUBMITTED" if pending_exc else "OPEN",
                    description=anomaly_to_create["description"],
                    employee_explanation=pending_exc.description if pending_exc else "",
                )

            cursor += timedelta(days=1)

        if emp_unresolved_anomalies >= repeated_threshold:
            AttendanceAnomaly.objects.create(
                employee=emp,
                source_report=source_report,
                personnel_no=emp.personnel_no,
                anomaly_date=end_date,
                anomaly_type="REPEATED_ANOMALY",
                severity="HIGH",
                status="OPEN",
                description=(
                    f"{emp.full_name} ({emp.personnel_no}) accumulated {emp_unresolved_anomalies} "
                    f"unresolved attendance/biometric anomalies between {start_date} and {end_date}."
                ),
            )
            if emp.user_id:
                notify_users(
                    [emp.user],
                    title="Attendance Anomalies Require Your Explanation",
                    message=(
                        f"{emp_unresolved_anomalies} attendance record anomalies were flagged on your profile "
                        f"for {start_date} to {end_date}. Please review and submit explanations where applicable."
                    ),
                    category="ANOMALY",
                    link_path="/exceptions",
                )

    return {
        "employees_evaluated": len(target_employees),
        "evaluated_days": evaluated_count,
        "status_breakdown": status_counts,
    }
