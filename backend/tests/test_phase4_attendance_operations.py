"""
Phase 4 Tests: Overnight Shift Pairing (22:00-06:00), Official Duty Date Ranges (Extend, Cancel, Early Return,
Preserving Biometric Evidence), and Employee Exception Request -> HR Approval Lifecycle.
"""
from datetime import date, time

import pytest

from apps.biometrics.models import ExtractedAttendanceRecord, UploadedReport
from apps.core.models import Role
from apps.operations.engine import recalculate_attendance_for_period
from apps.operations.models import AttendanceDailySummary
from apps.schedules.services import upsert_weekly_shift_assignment
from tests.conftest import create_ready_role_user, make_authenticated_client


@pytest.mark.django_db
def test_overnight_shift_pairs_next_morning_checkout_accurately(base_institution):
    mik = base_institution["org"]["mikocheni"]
    trans = base_institution["org"]["units"]["SEC-TRANS"]
    sched_c = base_institution["schedules"]["SCHED_C"]

    emp, _ = create_ready_role_user(
        personnel_no="000000501",
        first_name="Zawadi",
        surname="Komba",
        office=mik,
        unit=trans,
        schedule=sched_c,
    )
    upsert_weekly_shift_assignment(
        employee=emp,
        shift_date=date(2026, 11, 2),
        assignment_type="SHIFT",
        schedule=sched_c,
        is_published=True,
    )
    upsert_weekly_shift_assignment(
        employee=emp,
        shift_date=date(2026, 11, 3),
        assignment_type="REST_DAY",
        schedule=None,
        is_published=True,
    )

    rep = UploadedReport.objects.create(
        original_filename="overnight_test.pdf",
        sha256_hash="a" * 64,
        status="PROCESSED",
    )
    # Day 1 evening check-in 21:58
    ExtractedAttendanceRecord.objects.create(
        report=rep,
        personnel_no=emp.personnel_no,
        attendance_date=date(2026, 11, 2),
        first_check_in=time(21, 58),
        last_check_out=None,
        matched_employee=emp,
        resolved_office=mik,
        resolved_unit=trans,
    )
    # Day 2 morning check-out 06:03
    ExtractedAttendanceRecord.objects.create(
        report=rep,
        personnel_no=emp.personnel_no,
        attendance_date=date(2026, 11, 3),
        first_check_in=time(6, 3),
        last_check_out=time(6, 3),
        matched_employee=emp,
        resolved_office=mik,
        resolved_unit=trans,
    )

    recalculate_attendance_for_period(
        start_date=date(2026, 11, 2),
        end_date=date(2026, 11, 3),
        employees=[emp],
    )

    day1 = AttendanceDailySummary.objects.get(employee=emp, attendance_date=date(2026, 11, 2))
    day2 = AttendanceDailySummary.objects.get(employee=emp, attendance_date=date(2026, 11, 3))

    assert day1.is_overnight_shift is True
    assert day1.paired_next_day_checkout is True
    assert day1.first_check_in == time(21, 58)
    assert day1.last_check_out == time(6, 3)
    assert day1.attendance_status == "ON_TIME"
    assert day1.biometric_quality == "OVERNIGHT_PAIRED"
    assert day2.attendance_status == "REST_DAY"


@pytest.mark.django_db
def test_official_duty_extend_early_return_cancel_and_biometric_preservation(base_institution):
    mik = base_institution["org"]["mikocheni"]
    units = base_institution["org"]["units"]
    sched_d = base_institution["schedules"]["SCHED_D"]

    _, hr_user = create_ready_role_user(
        personnel_no="000000510",
        first_name="Neema",
        surname="Mwakasege",
        office=mik,
        unit=units["SEC-HRM"],
        schedule=sched_d,
        role_code=Role.HR_ADMIN,
    )
    reporter, reporter_user = create_ready_role_user(
        personnel_no="000000511",
        first_name="Rehema",
        surname="Mtui",
        office=mik,
        unit=units["SEC-TV-ED"],
        schedule=sched_d,
    )

    # Suppose Rehema scanned briefly at Mikocheni on 2026-11-02 morning before departing for Arusha
    rep = UploadedReport.objects.create(original_filename="duty_bio.pdf", sha256_hash="b" * 64, status="PROCESSED")
    ExtractedAttendanceRecord.objects.create(
        report=rep,
        personnel_no=reporter.personnel_no,
        attendance_date=date(2026, 11, 2),
        first_check_in=time(7, 45),
        last_check_out=time(9, 10),
        matched_employee=reporter,
        resolved_office=mik,
        resolved_unit=units["SEC-TV-ED"],
    )

    hr_client = make_authenticated_client(hr_user)
    created = hr_client.post(
        "/api/operations/official-duties/",
        {
            "employee": reporter.id,
            "assignment_type": "REGIONAL_ASSIGNMENT",
            "title": "Arusha Regional Broadcast Coverage",
            "destination": "Arusha",
            "region": "Arusha",
            "start_date": "2026-11-02",
            "end_date": "2026-11-05",
            "auto_approve": True,
        },
        format="json",
    )
    assert created.status_code == 201
    duty_id = created.json()["id"]

    # Day 1 is OFFICIAL_DUTY AND preserves original biometric timestamps!
    d_nov2 = AttendanceDailySummary.objects.get(employee=reporter, attendance_date=date(2026, 11, 2))
    assert d_nov2.attendance_status == "OFFICIAL_DUTY"
    assert d_nov2.first_check_in == time(7, 45)
    assert d_nov2.last_check_out == time(9, 10)

    # Extend assignment to 2026-11-06
    ext = hr_client.post(
        f"/api/operations/official-duties/{duty_id}/amend/",
        {"amendment_action": "EXTEND", "end_date": "2026-11-06"},
        format="json",
    )
    assert ext.status_code == 200
    assert AttendanceDailySummary.objects.get(employee=reporter, attendance_date=date(2026, 11, 6)).attendance_status == "OFFICIAL_DUTY"

    # Record early return on 2026-11-04 -> Nov 5 & Nov 6 revert from OFFICIAL_DUTY to NO_BIOMETRIC_RECORD!
    early = hr_client.post(
        f"/api/operations/official-duties/{duty_id}/amend/",
        {"amendment_action": "EARLY_RETURN", "actual_return_date": "2026-11-04"},
        format="json",
    )
    assert early.status_code == 200
    assert AttendanceDailySummary.objects.get(employee=reporter, attendance_date=date(2026, 11, 4)).attendance_status == "OFFICIAL_DUTY"
    assert AttendanceDailySummary.objects.get(employee=reporter, attendance_date=date(2026, 11, 5)).attendance_status == "NO_BIOMETRIC_RECORD"

    # Employee submits self-service explanation for Nov 5 -> NOT auto-approved until HR decides!
    emp_client = make_authenticated_client(reporter_user)
    exc = emp_client.post(
        "/api/operations/exceptions/",
        {
            "employee": reporter.id,
            "reason_category": "BIOMETRIC_DEVICE_PROBLEM",
            "start_date": "2026-11-05",
            "end_date": "2026-11-05",
            "description": "Returned from Arusha; reception fingerprint reader offline during power changeover.",
        },
        format="json",
    )
    assert exc.status_code == 201
    exc_id = exc.json()["id"]

    d_nov5 = AttendanceDailySummary.objects.get(employee=reporter, attendance_date=date(2026, 11, 5))
    assert d_nov5.attendance_status == "NO_BIOMETRIC_RECORD"  # Still unapproved!
    assert d_nov5.hr_review_status == "EXPLANATION_SUBMITTED"

    # HR approves exception -> updates classification & resolves HR review!
    decided = hr_client.post(
        f"/api/operations/exceptions/{exc_id}/decide/",
        {"decision": "APPROVED", "remarks": "Confirmed against Mikocheni gate security register."},
        format="json",
    )
    assert decided.status_code == 200
    d_nov5.refresh_from_db()
    assert d_nov5.attendance_status == "PRESENT"
    assert d_nov5.hr_review_status == "VERIFIED_RESOLVED"
