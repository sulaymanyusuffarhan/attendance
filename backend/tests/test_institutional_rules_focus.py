"""
Targeted acceptance tests covering:
1. Official TBC Organogram + Operational Subsections/Teams (Network & Security, Broadcasting) with dedicated Team Leads.
2. Schedule Management: Normal Mon-Fri schedules, weekly shifts, overnight shifts, rest days, and non-deletable historical schedule changes.
3. Official Duty & Attendance Exceptions: Date-range registration, extensions, return-date changes, and appended explanations without deleting previous history.
4. Identical First-In-Last-Out timestamps never treated as proof of absenteeism.
"""
from datetime import date, time
import pytest
from rest_framework.test import APIClient

from apps.biometrics.models import ExtractedAttendanceRecord, UploadedReport
from apps.core.models import Role, User, UserRole
from apps.core.services import ensure_rbac_seeded
from apps.operations.engine import recalculate_attendance_for_period
from apps.operations.models import (
    AttendanceAnomaly,
    AttendanceDailySummary,
    AttendanceExceptionRequest,
    OfficialDutyAssignment,
)
from apps.organization.services import create_employee_and_account, seed_official_tbc_structure
from apps.schedules.models import ScheduleAssignment, seed_default_schedules_and_holidays


@pytest.mark.django_db
def test_operational_subsections_team_leads_historical_schedules_and_non_destructive_amendments():
    ensure_rbac_seeded()
    org = seed_official_tbc_structure()
    schedules = seed_default_schedules_and_holidays()
    mik = org["mikocheni"]
    units = org["units"]

    hr_user = User.objects.create_user(
        username="hr.focus", password="StrongPassword123!", must_change_password=False
    )
    UserRole.objects.create(
        user=hr_user, role=Role.objects.get(code=Role.HR_ADMIN), is_active=True
    )
    client = APIClient()
    client.force_authenticate(user=hr_user)

    # 1. Operational Subsections / Teams (Network & Security + Broadcasting) with their own Team Leads
    netsec_lead, _ = create_employee_and_account(
        personnel_no="000000201",
        first_name="Kelvin",
        surname="Mushi",
        office=mik,
        primary_unit=units["TEAM-NETSEC"],
        job_title="Network & Security Team Lead",
        default_schedule=schedules["SCHED_D"],
        assignment_effective_date=date(2026, 11, 1),
        actor=hr_user,
    )
    bcast_lead, _ = create_employee_and_account(
        personnel_no="000000202",
        first_name="Zawadi",
        surname="Komba",
        office=mik,
        primary_unit=units["TEAM-BCAST"],
        job_title="Broadcasting Team Lead",
        default_schedule=schedules["SCHED_D"],
        assignment_effective_date=date(2026, 11, 1),
        actor=hr_user,
    )

    # Assign Team Leads via API and create an additional operational SUBSECTION with its own Team Lead
    r_ns = client.patch(
        f"/api/organization/units/{units['TEAM-NETSEC'].id}/",
        {"head_employee": netsec_lead.id},
        format="json",
    )
    assert r_ns.status_code == 200
    r_bc = client.patch(
        f"/api/organization/units/{units['TEAM-BCAST'].id}/",
        {"head_employee": bcast_lead.id},
        format="json",
    )
    assert r_bc.status_code == 200

    # Verify both operational subdivisions remain separate from the official organogram AND auto-bind TEAM_LEAD roles
    assert r_ns.data["is_official_organogram"] is False
    assert r_bc.data["is_official_organogram"] is False
    assert UserRole.objects.filter(
        user=netsec_lead.user,
        role__code=Role.TEAM_LEAD,
        organizational_unit=units["TEAM-NETSEC"],
        is_active=True,
    ).exists()
    assert UserRole.objects.filter(
        user=bcast_lead.user,
        role__code=Role.TEAM_LEAD,
        organizational_unit=units["TEAM-BCAST"],
        is_active=True,
    ).exists()

    # 2. Identical First-In-Last-Out Timestamps + Historical Schedule Change + Overnight & Rest Days
    rep = UploadedReport.objects.create(
        original_filename="focus_test_filo.pdf",
        file_size_bytes=2048,
        sha256_hash="f" * 64,
        uploaded_by=hr_user,
    )
    ExtractedAttendanceRecord.objects.create(
        report=rep,
        personnel_no="000000202",
        matched_employee=bcast_lead,
        resolved_office=mik,
        resolved_unit=units["TEAM-BCAST"],
        attendance_date=date(2026, 11, 2),
        first_check_in=time(7, 50),
        last_check_out=time(17, 5),
    )
    ExtractedAttendanceRecord.objects.create(
        report=rep,
        personnel_no="000000202",
        matched_employee=bcast_lead,
        resolved_office=mik,
        resolved_unit=units["TEAM-BCAST"],
        attendance_date=date(2026, 11, 3),
        first_check_in=time(7, 35),
        last_check_out=time(7, 35),
    )
    ExtractedAttendanceRecord.objects.create(
        report=rep,
        personnel_no="000000202",
        matched_employee=bcast_lead,
        resolved_office=mik,
        resolved_unit=units["TEAM-BCAST"],
        attendance_date=date(2026, 11, 5),
        first_check_in=time(21, 55),
        last_check_out=time(21, 55),
    )
    ExtractedAttendanceRecord.objects.create(
        report=rep,
        personnel_no="000000202",
        matched_employee=bcast_lead,
        resolved_office=mik,
        resolved_unit=units["TEAM-BCAST"],
        attendance_date=date(2026, 11, 6),
        first_check_in=time(6, 5),
        last_check_out=time(6, 5),
    )
    recalculate_attendance_for_period(
        start_date=date(2026, 11, 2),
        end_date=date(2026, 11, 7),
        employees=[bcast_lead],
    )

    # Verify Identical Timestamps on Nov 3 is NEVER classified as absent
    nov3 = AttendanceDailySummary.objects.get(employee=bcast_lead, attendance_date=date(2026, 11, 3))
    assert nov3.attendance_status == "IDENTICAL_TIMESTAMPS"
    assert nov3.biometric_quality == "IDENTICAL_TIMESTAMPS"
    assert nov3.hr_review_status == "PENDING_HR_VERIFICATION"
    assert nov3.attendance_status != "ABSENT"

    # Change base schedule effective Nov 5 via API -> closes Nov 1..Nov 4 without deleting history!
    r_sched = client.post(
        "/api/schedules/employee-assignments/",
        {
            "employee": bcast_lead.id,
            "schedule": schedules["SCHED_C"].id,
            "effective_from": "2026-11-05",
            "reason": "Switched to Overnight Transmission Shift from Nov 5",
        },
        format="json",
    )
    assert r_sched.status_code == 201

    hist_rows = list(ScheduleAssignment.objects.filter(employee=bcast_lead).order_by("effective_from"))
    assert len(hist_rows) == 2
    assert hist_rows[0].schedule.code == "SCHED_D"
    assert hist_rows[0].effective_to == date(2026, 11, 4)
    assert hist_rows[1].schedule.code == "SCHED_C"
    assert hist_rows[1].effective_to is None

    # Attempting to delete historical schedule assignment is strictly forbidden
    r_del_sched = client.delete(f"/api/schedules/employee-assignments/{hist_rows[0].id}/")
    assert r_del_sched.status_code == 403

    # Assign explicit Rest Day on Nov 6 via Weekly Shift API
    r_rest = client.post(
        "/api/schedules/weekly-assignments/",
        {
            "employee": bcast_lead.id,
            "shift_date": "2026-11-06",
            "assignment_type": "REST_DAY",
        },
        format="json",
    )
    assert r_rest.status_code == 201

    # Verify Nov 2 stayed SCHED_D ON_TIME, Nov 5 became Overnight Paired ON_TIME, and Nov 6 became REST_DAY
    assert AttendanceDailySummary.objects.get(
        employee=bcast_lead, attendance_date=date(2026, 11, 2)
    ).assigned_schedule.code == "SCHED_D"
    nov5 = AttendanceDailySummary.objects.get(employee=bcast_lead, attendance_date=date(2026, 11, 5))
    assert nov5.paired_next_day_checkout is True
    assert nov5.attendance_status == "ON_TIME"
    assert AttendanceDailySummary.objects.get(
        employee=bcast_lead, attendance_date=date(2026, 11, 6)
    ).attendance_status == "REST_DAY"

    # 3. Official Duty & Attendance Exceptions: Extend, Change Return Date & Append Explanations WITHOUT Deleting History
    r_duty = client.post(
        "/api/operations/official-duties/",
        {
            "employee": netsec_lead.id,
            "assignment_type": "TECHNICAL_INSTALLATION",
            "title": "Transmitter Firewall Upgrade",
            "destination": "Arusha",
            "region": "Arusha",
            "start_date": "2026-11-10",
            "end_date": "2026-11-12",
            "description": "Initial deployment authorization.",
            "auto_approve": True,
        },
        format="json",
    )
    assert r_duty.status_code == 201
    duty_id = r_duty.data["id"]

    # Extend to Nov 14, then record early actual_return_date Nov 13 & append supplemental explanation
    r_ext = client.post(
        f"/api/operations/official-duties/{duty_id}/amend/",
        {
            "amendment_action": "EXTEND",
            "end_date": "2026-11-14",
            "additional_explanation": "Extended two days for microwave link testing.",
            "remarks": "Approved extension",
        },
        format="json",
    )
    assert r_ext.status_code == 200

    r_ret = client.post(
        f"/api/operations/official-duties/{duty_id}/amend/",
        {
            "amendment_action": "EARLY_RETURN",
            "actual_return_date": "2026-11-13",
            "additional_explanation": "Completed commissioning one day early.",
            "remarks": "Returned Nov 13",
        },
        format="json",
    )
    assert r_ret.status_code == 200
    duty_obj = OfficialDutyAssignment.objects.get(pk=duty_id)
    assert duty_obj.version == 3
    assert [h["action"] for h in duty_obj.amendment_history] == [
        "CREATED_APPROVED",
        "EXTEND",
        "EARLY_RETURN",
    ]
    assert "Initial deployment authorization." in duty_obj.description
    assert "Extended two days for microwave link testing." in duty_obj.description
    assert "Completed commissioning one day early." in duty_obj.description

    # Deleting Official Duty history is strictly blocked
    assert client.delete(f"/api/operations/official-duties/{duty_id}/").status_code == 403

    # Submit explanation on Identical Timestamps anomaly twice -> both explanations preserved in history!
    anom = AttendanceAnomaly.objects.get(employee=bcast_lead, anomaly_date=date(2026, 11, 3))
    assert client.post(
        f"/api/operations/anomalies/{anom.id}/explain/",
        {"explanation": "Checked in at 07:35; power outage at gate reader at 17:05."},
        format="json",
    ).status_code == 200
    assert client.post(
        f"/api/operations/anomalies/{anom.id}/explain/",
        {"explanation": "Attached signed security gate logbook confirmation."},
        format="json",
    ).status_code == 200

    anom.refresh_from_db()
    assert "power outage at gate reader" in anom.employee_explanation
    assert "signed security gate logbook" in anom.employee_explanation

    exc = AttendanceExceptionRequest.objects.get(employee=bcast_lead, start_date=date(2026, 11, 3))
    assert exc.version == 2
    assert len(exc.amendment_history) == 1
    assert client.delete(f"/api/operations/exceptions/{exc.id}/").status_code == 403


@pytest.mark.django_db
def test_docker_redis_kombu_compatibility_upload_fallback_and_tbc_logo_reports(monkeypatch):
    """
    Regression test for Windows Docker Redis/Kombu compatibility, synchronous broker fallback on
    PDF upload, and official TBC logo embedding in PDF & Excel institutional exports.
    """
    from django.contrib.auth import get_user_model
    from django.core.files.uploadedfile import SimpleUploadedFile
    from django.core.management import call_command
    from kombu import Connection
    from rest_framework.test import APIClient
    from apps.analytics.reports import TBC_LOGO_PATH, render_report_excel, render_report_pdf
    from samples.generate_sample_zkteco_pdf import build_sample_zkteco_pdf_bytes
    import apps.biometrics.views as bio_views

    UserModel = get_user_model()

    # 1. Verify Kombu Redis transport initializes without VersionMismatch (requires redis>=6.1.0)
    conn = Connection("redis://localhost:6379/0")
    ch_cls = conn.transport.Channel
    ch = ch_cls.__new__(ch_cls)
    assert ch._get_client() is not None

    # 2. Verify PDF upload succeeds (201) via synchronous fallback even if Celery broker fails
    call_command("seed_dev_data")
    it_admin = UserModel.objects.get(username="baraka.kileo")
    client = APIClient()
    client.force_authenticate(user=it_admin)

    def _broken_delay(*args, **kwargs):
        raise RuntimeError("Simulated broker outage")

    monkeypatch.setattr(bio_views.process_uploaded_report_task, "delay", _broken_delay)

    pdf_bytes = build_sample_zkteco_pdf_bytes()
    # Slightly pad trailing comment so SHA256 differs from seeded report
    unique_pdf = pdf_bytes + b"\n% TBC fallback verification\n"
    upload_file = SimpleUploadedFile("fallback_zkteco.pdf", unique_pdf, content_type="application/pdf")
    res = client.post("/api/biometrics/reports/upload/", {"file": upload_file}, format="multipart")
    assert res.status_code == 201
    assert res.data["status"] in {"SUCCESS", "REQUIRES_VERIFICATION"}
    assert res.data["summary"]["rows_extracted"] >= 100

    # 3. Verify official TBC logo asset exists and embeds cleanly in PDF & Excel institutional reports
    assert TBC_LOGO_PATH.exists()
    sample_payload = {
        "metadata": {
            "title": "Institutional Monthly Attendance Report",
            "period_label": "2026-11",
            "unit_label": "All TBC Units",
            "office_label": "Mikocheni & Tazara",
            "generated_at": "2026-11-28T05:00:00Z",
            "generated_by": "neema.mwakasege",
        },
        "summary": {"total_records": 125, "on_time": 92},
        "columns": ["Employee", "Unit", "Status"],
        "rows": [["Salma Bakari", "Broadcasting Operations Team", "ON_TIME"]],
    }
    pdf_out = render_report_pdf(sample_payload)
    xlsx_out = render_report_excel(sample_payload)
    assert pdf_out.startswith(b"%PDF")
    assert len(pdf_out) > 5000
    assert len(xlsx_out) > 5000

