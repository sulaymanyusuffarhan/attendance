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


@pytest.mark.django_db
def test_borderless_split_header_ocr_and_failed_reupload_reprocess(monkeypatch):
    """
    Verifies:
      1. Borderless / horizontal-rule-only ZKTeco PDF with 2-row split headers, DD/MM/YYYY dates, and HH:MM:SS seconds
      2. Raw Punch Transaction ZKTeco PDF ('Punch Time' with embedded datetime '2026-11-04 07:52:10') collapsed to FILO
      3. Scanned raster-only ZKTeco PDF extracted via Tesseract OCR single-space line fallback
      4. Re-uploading a previously FAILED/QUEUED report auto-reprocesses (200) instead of 409 Conflict
      5. HR Admin can reprocess a report (200) without 403 Forbidden
    """
    import shutil
    import types
    import sys
    import fitz
    from django.contrib.auth import get_user_model
    from django.core.files.uploadedfile import SimpleUploadedFile
    from django.core.management import call_command
    from rest_framework.test import APIClient
    from apps.biometrics.models import UploadedReport
    from apps.biometrics.parser import parse_zkteco_pdf_bytes

    # 1. Build a borderless ZKTeco PDF (horizontal header line only, 2-row split header, DD/MM/YYYY, HH:MM:SS)
    doc = fitz.open()
    page = doc.new_page(width=792, height=612)
    page.insert_text((40, 40), "ZKTime Web 2.0.4.14958 - First In & Last Out", fontsize=13)
    page.insert_text((40, 60), "Report Period: 03/11/2026 - 04/11/2026", fontsize=10)
    cols_x = [40, 180, 270, 380, 480, 580]
    top_hdr = ["Department", "Personnel", "First", "Att.", "First", "Last"]
    bot_hdr = ["Name", "No.", "Name", "Date", "In", "Out"]
    for x, t1, t2 in zip(cols_x, top_hdr, bot_hdr):
        page.insert_text((x, 90), t1, fontsize=10)
        page.insert_text((x, 103), t2, fontsize=10)
    page.draw_line((35, 108), (700, 108))

    sample_rows = [
        ("ICT", "100001", "Baraka", "03/11/2026", "07:48:23", "17:04:51"),
        ("PUBLIC RADIO", "100007", "15", "03/11/2026", "08:02:11", "08:02:11"),
        ("ICT", "100001", "Baraka", "04/11/2026", "07:55:00", "--"),
    ]
    y = 126
    for r in sample_rows:
        for x, val in zip(cols_x, r):
            page.insert_text((x, y), val, fontsize=10)
        y += 18
    borderless_bytes = doc.tobytes()
    doc.close()

    parsed_borderless = parse_zkteco_pdf_bytes(borderless_bytes)
    assert len(parsed_borderless.rows) == 3
    assert parsed_borderless.rows[0]["personnel_no"] == "100001"
    assert str(parsed_borderless.rows[0]["first_check_in"]) == "07:48:23"
    assert str(parsed_borderless.rows[0]["last_check_out"]) == "17:04:51"

    # 2. Build a Raw Punch Transaction ZKTeco PDF with embedded 'YYYY-MM-DD HH:MM:SS' in 'Punch Time' (no Date column)
    tx_doc = fitz.open()
    tx_page = tx_doc.new_page(width=792, height=612)
    tx_cols = [40, 180, 290, 420]
    for x, h in zip(tx_cols, ["Department", "Personnel ID", "First Name", "Punch Time"]):
        tx_page.insert_text((x, 80), h, fontsize=10)
    for idx_r, r in enumerate(
        [
            ("ICT", "100001", "Baraka", "2026-11-05 07:44:12"),
            ("ICT", "100001", "Baraka", "2026-11-05 17:19:03"),
        ]
    ):
        for x, val in zip(tx_cols, r):
            tx_page.insert_text((x, 105 + idx_r * 18), val, fontsize=10)
    tx_bytes = tx_doc.tobytes()
    tx_doc.close()

    parsed_tx = parse_zkteco_pdf_bytes(tx_bytes)
    assert len(parsed_tx.rows) == 1
    assert str(parsed_tx.rows[0]["first_check_in"]) == "07:44:12"
    assert str(parsed_tx.rows[0]["last_check_out"]) == "17:19:03"

    # 3. Rasterize into a pure scanned image PDF (zero text layer -> Tesseract OCR single-space output!)
    src_doc = fitz.open(stream=borderless_bytes, filetype="pdf")
    pix = src_doc[0].get_pixmap(dpi=150)
    img_pdf = fitz.open()
    img_page = img_pdf.new_page(width=792, height=612)
    img_page.insert_image(img_page.rect, stream=pix.tobytes("png"))
    scanned_bytes = img_pdf.tobytes()
    img_pdf.close()
    src_doc.close()

    if shutil.which("tesseract") is None:
        fake_tess = types.ModuleType("pytesseract")
        fake_tess.Output = types.SimpleNamespace(DICT="dict")
        fake_tess.image_to_string = lambda _img: (
            "ZKTime Web 2.0.4.14958\n"
            "Report Period: 03/11/2026 - 04/11/2026\n"
            "ICT 100001 Baraka 03/11/2026 07:48:23 17:04:51\n"
            "PUBLIC RADIO 100007 15 03/11/2026 08:02:11 08:02:11\n"
        )
        fake_tess.image_to_data = lambda _img, output_type=None: {"text": [], "conf": []}
        monkeypatch.setitem(sys.modules, "pytesseract", fake_tess)

    parsed_scanned = parse_zkteco_pdf_bytes(scanned_bytes)
    assert parsed_scanned.extraction_method == "TESSERACT_OCR_FALLBACK"
    assert len(parsed_scanned.rows) == 2

    # 4. Verify FAILED/QUEUED re-upload auto-reprocesses (200 OK instead of 409) & HR Admin can reprocess (200 OK)
    call_command("seed_dev_data")
    UserModel = get_user_model()
    it_admin = UserModel.objects.get(username="baraka.kileo")
    hr_admin = UserModel.objects.get(username="neema.mwakasege")

    it_client = APIClient()
    it_client.force_authenticate(user=it_admin)
    r1 = it_client.post(
        "/api/biometrics/reports/upload/",
        {"file": SimpleUploadedFile("borderless_zk.pdf", borderless_bytes, content_type="application/pdf")},
        format="multipart",
    )
    assert r1.status_code == 201
    rep_id = r1.data["id"]

    UploadedReport.objects.filter(pk=rep_id).update(status="FAILED")
    r2 = it_client.post(
        "/api/biometrics/reports/upload/",
        {"file": SimpleUploadedFile("borderless_zk.pdf", borderless_bytes, content_type="application/pdf")},
        format="multipart",
    )
    assert r2.status_code == 200
    assert r2.data["status"] in {"PROCESSED", "REQUIRES_VERIFICATION"}

    hr_client = APIClient()
    hr_client.force_authenticate(user=hr_admin)
    r_reproc = hr_client.post(f"/api/biometrics/reports/{rep_id}/reprocess/")
    assert r_reproc.status_code == 200


@pytest.mark.django_db
def test_auto_create_employee_profiles_on_biometric_and_csv_import_and_alias_backfill():
    """
    Verifies:
      1. Importing a ZKTeco PDF with new members automatically creates Employee profiles & attendance summaries
         instead of raising 'has no matching TBC employee profile' (UNMAPPED_EMPLOYEE) anomalies.
      2. Mapping a ZKTeco DepartmentAlias automatically reassigns imported staff to the mapped TBC unit.
      3. Importing an Employee CSV/Excel list creates new members and enriches existing auto-created profiles.
    """
    import fitz
    from django.contrib.auth import get_user_model
    from django.core.files.uploadedfile import SimpleUploadedFile
    from django.core.management import call_command
    from rest_framework.test import APIClient
    from apps.operations.models import AttendanceAnomaly, AttendanceDailySummary
    from apps.organization.models import DepartmentAlias, Employee, OrganizationalUnit

    call_command("seed_dev_data")
    UserModel = get_user_model()
    hr_admin = UserModel.objects.get(username="neema.mwakasege")
    client = APIClient()
    client.force_authenticate(user=hr_admin)

    # 1. Upload a ZKTeco PDF for October 2025 containing 2 brand-new TBC staff (900501 and 900502)
    doc = fitz.open()
    page = doc.new_page(width=792, height=612)
    cols_x = [40, 200, 310, 430, 530, 620]
    for x, h in zip(cols_x, ["Department", "Personnel No.", "First Name", "Date", "First In", "Last Out"]):
        page.insert_text((x, 70), h, fontsize=10)
    for idx_r, r in enumerate(
        [
            ("DIGITAL MEDIA LAB", "900501", "Asha Mkwawa", "2025-10-06", "07:50", "17:05"),
            ("ICT", "900502", "Daudi", "2025-10-06", "08:01", "17:12"),
        ]
    ):
        for x, val in zip(cols_x, r):
            page.insert_text((x, 95 + idx_r * 18), val, fontsize=10)
    oct_pdf = doc.tobytes()
    doc.close()

    up_res = client.post(
        "/api/biometrics/reports/upload/",
        {"file": SimpleUploadedFile("tbc_oct_2025.pdf", oct_pdf, content_type="application/pdf")},
        format="multipart",
    )
    assert up_res.status_code == 201
    assert up_res.data["summary"]["auto_created_employees"] == 2
    assert AttendanceAnomaly.objects.filter(anomaly_type="UNMAPPED_EMPLOYEE").count() == 0

    emp_asha = Employee.objects.get(personnel_no="900501")
    emp_daudi = Employee.objects.get(personnel_no="900502")
    assert emp_asha.full_name == "Asha Mkwawa"
    assert emp_daudi.primary_unit.code == "SEC-ICT"  # Matched existing ICT DepartmentAlias!
    assert AttendanceDailySummary.objects.filter(employee=emp_asha, attendance_date="2025-10-06").exists()

    # Latest uploaded period automatically reflects October 2025 (2025-10)
    periods_res = client.get("/api/biometrics/reports/periods/")
    assert periods_res.status_code == 200
    assert periods_res.data["latest"]["year"] == 2025
    assert periods_res.data["latest"]["month"] == 10

    overview_res = client.get("/api/analytics/overview/")
    assert overview_res.status_code == 200
    assert overview_res.data["period"] == {"year": 2025, "month": 10}
    drill_pnos = {d["personnel_no"] for d in overview_res.data["drilldown_employees"]}
    assert "900501" in drill_pnos and "900502" in drill_pnos

    # 2. Map 'DIGITAL MEDIA LAB' alias -> SEC-ICT and verify Asha moves out of UNIT-ZK-IMPORTED automatically
    dml_alias = DepartmentAlias.objects.get(source_label="DIGITAL MEDIA LAB")
    sec_ict = OrganizationalUnit.objects.get(code="SEC-ICT")
    patch_res = client.patch(
        f"/api/organization/department-aliases/{dml_alias.id}/",
        {"organizational_unit": sec_ict.id, "status": "CONFIRMED"},
        format="json",
    )
    assert patch_res.status_code == 200
    emp_asha.refresh_from_db()
    assert emp_asha.primary_unit_id == sec_ict.id

    # 3. Import a CSV employee list containing 1 existing auto-created member (900502) + 1 brand-new member (900503)
    csv_bytes = (
        "Personnel No,First Name,Surname,Email,Office,Department,Job Title\n"
        "900502,Daudi,Mwakalobo,daudi.mwakalobo@tbc.go.tz,MIKOCHENI,SEC-ICT,Systems Engineer\n"
        "900503,Zainab,Kondo,zainab.kondo@tbc.go.tz,TAZARA,Broadcast Innovation Unit,Producer\n"
    ).encode("utf-8")
    imp_res = client.post(
        "/api/organization/employees/import-excel/",
        {"file": SimpleUploadedFile("roster.csv", csv_bytes, content_type="text/csv")},
        format="multipart",
    )
    assert imp_res.status_code == 201
    assert imp_res.data["imported_count"] == 1
    assert imp_res.data["updated_count"] == 1
    emp_daudi.refresh_from_db()
    assert emp_daudi.full_name == "Daudi Mwakalobo"
    assert Employee.objects.filter(personnel_no="900503").exists()


@pytest.mark.django_db
def test_pdf_binary_js_stream_weekend_attendance_pagination_and_branding():
    """
    Verifies:
      1. PDF binary stream containing random b'/JS' bytes or '/BaseFont /JSMincho' does NOT trigger false-positive
         security rejection, while real PDF dictionary '/S /JS' or '/JavaScript (...)' is still rejected.
      2. Employees who punch on Saturday, Sunday, or BOTH have their attendance recorded as PRESENT (with worked_minutes
         and WEEKEND_DUTY flag) instead of overwritten as REST_DAY, while employees with NO weekend punches stay REST_DAY.
      3. Weekend-capable schedule templates (SCHED_E Mon–Sat, SCHED_F Mon–Fri & Sun, SCHED_G 7-Day Mon–Sun) are seeded
         and evaluate Saturday/Sunday as SCHEDULED working days.
      4. Employee directory pagination (/api/organization/employees/?page=1&page_size=5) returns exact paginated slices.
      5. Institutional report exports contain TBC branding without 'UKWELI NA UHAKIKA'.
    """
    import io
    import fitz
    import openpyxl
    from django.contrib.auth import get_user_model
    from django.core.files.uploadedfile import SimpleUploadedFile
    from django.core.management import call_command
    from rest_framework.test import APIClient
    from apps.analytics.reports import render_report_excel
    from apps.biometrics.parser import MaliciousOrInvalidPDFError, validate_pdf_bytes
    from apps.operations.models import AttendanceDailySummary
    from apps.organization.models import Employee
    from apps.schedules.models import ScheduleAssignment, WorkSchedule

    call_command("seed_dev_data")
    User = get_user_model()
    hr_admin = User.objects.get(username="neema.mwakasege")
    client = APIClient()
    client.force_authenticate(user=hr_admin)

    # 1. Build a ZKTeco PDF covering Friday 2026-11-06, Saturday 2026-11-07, and Sunday 2026-11-08
    #    - 910001 works Saturday & Sunday (both weekend days!)
    #    - 910002 works Friday only and rests on Saturday & Sunday
    doc = fitz.open()
    page = doc.new_page(width=792, height=612)
    page.insert_text((40, 40), "ZKTime Web 2.0.4.14958 - First In & Last Out", fontsize=13)
    cols_x = [40, 170, 270, 390, 490, 590]
    headers = ["Department Name", "Personnel No.", "First Name", "Att. Date", "First Check In", "Last Check Out"]
    for x, h in zip(cols_x, headers):
        page.insert_text((x, 85), h, fontsize=10)
    rows = [
        ("ICT", "910001", "Weekend Both", "2026-11-06", "07:50", "17:05"),  # Friday
        ("ICT", "910001", "Weekend Both", "2026-11-07", "08:10", "16:40"),  # Saturday (510 mins)
        ("ICT", "910001", "Weekend Both", "2026-11-08", "09:00", "15:00"),  # Sunday (360 mins)
        ("ICT", "910002", "Weekday Rest", "2026-11-06", "07:55", "17:02"),  # Friday only
    ]
    y = 108
    for r in rows:
        for x, val in zip(cols_x, r):
            page.insert_text((x, y), val, fontsize=10)
        y += 18
    clean_pdf = doc.tobytes()
    doc.close()

    # Inject a harmless binary stream containing b"/JS" and a harmless font name "/JSMincho" before %%EOF
    eof_idx = clean_pdf.rfind(b"%%EOF")
    benign_stream_injection = (
        b"\n999 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /JSMincho /Length 28 >>\n"
        b"stream\n\x89\x50\x4e/JS\x00/JavaScript\xff\xfeend\nendstream\nendobj\n"
    )
    pdf_with_binary_js = clean_pdf[:eof_idx] + benign_stream_injection + clean_pdf[eof_idx:]

    # Must NOT fail validation!
    validate_pdf_bytes(pdf_with_binary_js)

    # Genuine PDF dictionary /JS action MUST still be blocked
    malicious_pdf = (
        clean_pdf[:eof_idx]
        + b"\n998 0 obj\n<< /Type /Action /S /JS /JS (app.alert(1)) >>\nendobj\n"
        + clean_pdf[eof_idx:]
    )
    with pytest.raises(MaliciousOrInvalidPDFError, match="Security policy violation"):
        validate_pdf_bytes(malicious_pdf)

    # Upload the PDF containing binary b"/JS" stream and verify Saturday + Sunday attendance!
    up_res = client.post(
        "/api/biometrics/reports/upload/",
        {"file": SimpleUploadedFile("zkteco_weekend_nov2026.pdf", pdf_with_binary_js, content_type="application/pdf")},
        format="multipart",
    )
    assert up_res.status_code == 201

    emp_weekend = Employee.objects.get(personnel_no="910001")
    emp_weekday = Employee.objects.get(personnel_no="910002")

    sat_summary = AttendanceDailySummary.objects.get(employee=emp_weekend, attendance_date="2026-11-07")
    sun_summary = AttendanceDailySummary.objects.get(employee=emp_weekend, attendance_date="2026-11-08")
    assert sat_summary.attendance_status == "PRESENT"
    assert sat_summary.worked_minutes == 510
    assert "WEEKEND_DUTY" in sat_summary.secondary_flags
    assert sun_summary.attendance_status == "PRESENT"
    assert sun_summary.worked_minutes == 360
    assert "WEEKEND_DUTY" in sun_summary.secondary_flags

    # Meanwhile 910002 who did NOT punch on Saturday/Sunday remains REST_DAY (never penalized as absent!)
    rest_sat = AttendanceDailySummary.objects.get(employee=emp_weekday, attendance_date="2026-11-07")
    rest_sun = AttendanceDailySummary.objects.get(employee=emp_weekday, attendance_date="2026-11-08")
    assert rest_sat.attendance_status == "REST_DAY"
    assert rest_sun.attendance_status == "REST_DAY"

    # 3. Verify SCHED_E (Mon–Sat), SCHED_F (Mon–Fri & Sun), and SCHED_G (7-Day Mon–Sun) templates exist
    sched_res = client.get("/api/schedules/templates/")
    assert sched_res.status_code == 200
    codes = {t["code"]: t["working_days"] for t in sched_res.data.get("results", sched_res.data)}
    assert codes["SCHED_E"] == [0, 1, 2, 3, 4, 5]
    assert codes["SCHED_F"] == [0, 1, 2, 3, 4, 6]
    assert codes["SCHED_G"] == [0, 1, 2, 3, 4, 5, 6]

    # Assign SCHED_E (Mon–Sat) to 910001 and verify Saturday becomes SCHEDULED (LATE/ON_TIME evaluated)
    sched_e = WorkSchedule.objects.get(code="SCHED_E")
    ScheduleAssignment.objects.filter(employee=emp_weekend).update(schedule=sched_e)
    emp_weekend.default_schedule = sched_e
    emp_weekend.save(update_fields=["default_schedule"])
    reproc = client.post(f"/api/biometrics/reports/{up_res.data['id']}/reprocess/")
    assert reproc.status_code == 200
    sat_summary.refresh_from_db()
    assert sat_summary.assigned_schedule_id == sched_e.id
    assert sat_summary.calculation_trace.get("day_type") == "SCHEDULED"
    assert sat_summary.attendance_status in {"ON_TIME", "EARLY_DEPARTURE"}  # 08:10 arrival within 15m grace, 16:40 departure

    # 4. Verify Employee Directory pagination (?page=1&page_size=5)
    page1 = client.get("/api/organization/employees/?page=1&page_size=5")
    page2 = client.get("/api/organization/employees/?page=2&page_size=5")
    assert page1.status_code == 200
    assert page2.status_code == 200
    assert len(page1.data["results"]) == 5
    assert page1.data["count"] >= 10
    assert {e["id"] for e in page1.data["results"]}.isdisjoint({e["id"] for e in page2.data["results"]})

    # 5. Verify report export header does NOT include 'UKWELI NA UHAKIKA'
    xlsx_bytes = render_report_excel(
        {
            "metadata": {
                "title": "Monthly Report",
                "period_label": "2026-11",
                "unit_label": "All TBC Units",
                "office_label": "Consolidated",
                "generated_at": "2026-11-28T06:00:00Z",
                "generated_by": "neema.mwakasege",
            },
            "summary": {"total": 2},
            "columns": ["Employee"],
            "rows": [["Weekend Both"]],
        }
    )
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
    header_text = str(wb.active["A1"].value or "")
    assert "TANZANIA BROADCASTING CORPORATION (TBC)" in header_text
    assert "UHAKIKA" not in header_text.upper()


@pytest.mark.django_db
def test_flexible_date_ranges_visualizations_and_employee_department_performance_rankings():
    """
    Verifies:
      1. Individual employee profile supports arbitrary cross-month date ranges (start_date -> end_date)
         and returns performance_summary + visualizations (daily_timeline, weekly_breakdown, status_chart).
      2. Overall analytics overview supports custom date ranges and orders drilldown_employees descending
         from best-performing employee to lowest, with explicit best_performing & underperforming lists.
      3. Department / Section performance rankings order units descending from best-performing department
         to underperforming departments requiring attention.
    """
    import fitz
    from django.contrib.auth import get_user_model
    from django.core.files.uploadedfile import SimpleUploadedFile
    from django.core.management import call_command
    from rest_framework.test import APIClient
    from apps.organization.models import Employee

    call_command("seed_dev_data")
    User = get_user_model()
    hr_admin = User.objects.get(username="neema.mwakasege")
    client = APIClient()
    client.force_authenticate(user=hr_admin)

    # Upload an October 2026 ZKTeco PDF where:
    # - 000000001 (Baraka Kileo, SEC-ICT) is 100% punctual across Mon-Fri 2026-10-26..2026-10-30
    # - 000000010 (Salma Bakari, SEC-COM-RAD) arrives late twice and misses 3 days in that week
    doc = fitz.open()
    page = doc.new_page(width=792, height=612)
    page.insert_text((40, 40), "ZKTime Web 2.0.4.14958 - First In & Last Out", fontsize=13)
    cols_x = [40, 170, 270, 390, 490, 590]
    headers = ["Department Name", "Personnel No.", "First Name", "Att. Date", "First Check In", "Last Check Out"]
    for x, h in zip(cols_x, headers):
        page.insert_text((x, 85), h, fontsize=10)
    rows = [
        ("ICT", "000000001", "Baraka", "2026-10-26", "07:45", "17:10"),
        ("ICT", "000000001", "Baraka", "2026-10-27", "07:50", "17:05"),
        ("ICT", "000000001", "Baraka", "2026-10-28", "07:48", "17:12"),
        ("ICT", "000000001", "Baraka", "2026-10-29", "07:52", "17:08"),
        ("ICT", "000000001", "Baraka", "2026-10-30", "07:55", "17:04"),
        ("COMMERCIAL RADIO", "000000010", "Salma", "2026-10-26", "09:40", "17:00"),
        ("COMMERCIAL RADIO", "000000010", "Salma", "2026-10-27", "09:50", "17:00"),
    ]
    y = 108
    for r in rows:
        for x, val in zip(cols_x, r):
            page.insert_text((x, y), val, fontsize=10)
        y += 18
    oct_pdf = doc.tobytes()
    doc.close()

    up_res = client.post(
        "/api/biometrics/reports/upload/",
        {"file": SimpleUploadedFile("zkteco_oct_late_range.pdf", oct_pdf, content_type="application/pdf")},
        format="multipart",
    )
    assert up_res.status_code == 201

    baraka = Employee.objects.get(personnel_no="000000001")
    salma = Employee.objects.get(personnel_no="000000010")

    # 1. Cross-month Employee Profile Date Range (2026-10-26 -> 2026-11-10)
    prof_res = client.get(
        f"/api/operations/employee-profile/{baraka.id}/?start_date=2026-10-26&end_date=2026-11-10"
    )
    assert prof_res.status_code == 200
    assert prof_res.data["date_range"]["mode"] == "range"
    assert prof_res.data["date_range"]["start_date"] == "2026-10-26"
    assert prof_res.data["date_range"]["end_date"] == "2026-11-10"
    assert prof_res.data["performance_summary"]["has_evaluated_activity"] is True
    assert prof_res.data["performance_summary"]["worked_hours"] > 35
    assert len(prof_res.data["visualizations"]["daily_timeline"]) >= 10
    assert len(prof_res.data["visualizations"]["weekly_breakdown"]) >= 2
    assert len(prof_res.data["visualizations"]["status_chart"]) >= 1

    # 2. Analytics Overview for 2026-10-26..2026-10-30: verify descending employee & department rankings
    ov_res = client.get("/api/analytics/overview/?start_date=2026-10-26&end_date=2026-10-30")
    assert ov_res.status_code == 200
    assert ov_res.data["date_range"]["label"] == "2026-10-26 to 2026-10-30"

    drill = [e for e in ov_res.data["drilldown_employees"] if e["has_evaluated_activity"]]
    scores = [e["performance_score"] for e in drill]
    assert scores == sorted(scores, reverse=True)
    assert drill[0]["personnel_no"] == "000000001"
    assert drill[0]["performance_score"] >= 95.0

    under_pnos = [e["personnel_no"] for e in ov_res.data["employee_performance"]["underperforming"]]
    assert salma.personnel_no in under_pnos

    # 3. Department Rankings: descending scores + underperforming departments surfaced
    dept_all = [d for d in ov_res.data["department_performance"]["all_ranked_descending"] if d["has_evaluated_activity"]]
    dept_scores = [d["performance_score"] for d in dept_all]
    assert dept_scores == sorted(dept_scores, reverse=True)
    assert any(d["code"] == "SEC-ICT" for d in ov_res.data["department_performance"]["best_performing"])
    assert any(d["code"] == "SEC-COM-RAD" for d in ov_res.data["department_performance"]["underperforming"])

    # 4. Institutional report generation with custom start_date & end_date
    rep_res = client.get(
        "/api/analytics/reports/generate/?report_code=INSTITUTIONAL_MONTHLY&start_date=2026-10-26&end_date=2026-11-10&export_format=json"
    )
    assert rep_res.status_code == 200
    assert rep_res.data["metadata"]["period_label"] == "2026-10-26 to 2026-11-10"
    assert "Performance Score (%)" in rep_res.data["columns"]


@pytest.mark.django_db
def test_purge_sample_employees_differential_reimport_and_editable_offices(base_institution):
    """
    Verifies all 4 operational requirements:
    1. Seeded sample employees (@dev.tbc.local) can be purged safely without locking out
       admin login accounts linked to sample profiles.
    2. Re-importing a previously uploaded ZKTeco PDF (or Excel/CSV with only_missing=true)
       imports ONLY the missing employee IDs that previously collided with sample employees,
       without duplicating or overwriting already-imported real employees.
    3. Employee Office (Mikocheni <-> Tazara) can be edited individually or in bulk, syncing
       existing attendance summaries immediately, and default_office_id is respected on upload.
    4. Employee profile returns explicit formula_breakdown for live score explanation.
    """
    import fitz
    from django.core.files.uploadedfile import SimpleUploadedFile
    from apps.biometrics.models import ExtractedAttendanceRecord
    from apps.organization.models import Employee
    from tests.conftest import create_ready_role_user, make_authenticated_client

    mik = base_institution["org"]["mikocheni"]
    taz = base_institution["org"]["tazara"]
    units = base_institution["org"]["units"]
    sched_d = base_institution["schedules"]["SCHED_D"]

    # Create sample employees (000000001 IT_ADMIN, 000000002 HR_ADMIN, 000000015 ordinary sample employee)
    it_emp, it_user = create_ready_role_user(
        personnel_no="000000001",
        first_name="Baraka",
        surname="Kileo",
        office=mik,
        unit=units["SEC-ICT"],
        schedule=sched_d,
        role_code=Role.IT_ADMIN,
    )
    it_emp.official_email = "baraka.kileo@dev.tbc.local"
    it_emp.save(update_fields=["official_email"])

    hr_emp, hr_user = create_ready_role_user(
        personnel_no="000000002",
        first_name="Neema",
        surname="Mwakasege",
        office=mik,
        unit=units["SEC-HRM"],
        schedule=sched_d,
        role_code=Role.HR_ADMIN,
    )
    hr_emp.official_email = "neema.mwakasege@dev.tbc.local"
    hr_emp.save(update_fields=["official_email"])

    lib_emp, _ = create_ready_role_user(
        personnel_no="000000015",
        first_name="Faraja",
        surname="Mwangosi",
        office=taz,
        unit=units["UNIT-LIBRARY"],
        schedule=sched_d,
        role_code=Role.EMPLOYEE,
    )
    lib_emp.official_email = "faraja.mwangosi@dev.tbc.local"
    lib_emp.save(update_fields=["official_email"])

    # Build a real ZKTeco PDF containing IDs '1', '2', '15' (which collide with sample IDs!)
    # PLUS real non-colliding IDs '201' and '202' (which have no Office column, so default to Mikocheni)
    doc = fitz.open()
    page = doc.new_page(width=720, height=420)
    page.insert_text((40, 45), "First In Last Out", fontsize=14)
    page.insert_text((40, 65), "2026-11-16 - 2026-11-17", fontsize=11)
    cols_x = [40, 160, 250, 360, 460, 540]
    headers = ["Department", "Personnel No.", "First Name", "Date", "First In", "Last Out"]
    for x, h in zip(cols_x, headers):
        page.insert_text((x, 85), h, fontsize=10)
    rows = [
        ("ICT", "1", "RealOne Musa", "2026-11-16", "07:50", "17:05"),
        ("HR", "2", "RealTwo Asha", "2026-11-16", "07:55", "17:02"),
        ("LIBRARY", "15", "RealFifteen Juma", "2026-11-16", "08:00", "17:00"),
        ("MARKETING", "201", "Halima Soko", "2026-11-16", "07:45", "17:10"),
        ("MARKETING", "202", "Kassim Doto", "2026-11-16", "08:25", "17:05"),
    ]
    y = 108
    for r in rows:
        for x, val in zip(cols_x, r):
            page.insert_text((x, y), val, fontsize=10)
        y += 18
    real_pdf_bytes = doc.tobytes()
    doc.close()

    it_client = make_authenticated_client(it_user)
    hr_client = make_authenticated_client(hr_user)

    # Upload the real PDF initially: '201' and '202' get created at Mikocheni; '1','2','15' hit sample employees!
    up1 = it_client.post(
        "/api/biometrics/reports/upload/",
        {"file": SimpleUploadedFile("tbc_real_nov_2026.pdf", real_pdf_bytes, content_type="application/pdf")},
        format="multipart",
    )
    assert up1.status_code == 201
    emp_201 = Employee.objects.get(personnel_no="201")
    emp_202 = Employee.objects.get(personnel_no="202")
    assert emp_201.office == mik
    assert emp_202.office == mik

    # Edit 201's Office from Mikocheni -> Tazara via PATCH and verify AttendanceDailySummary syncs immediately
    patch_201 = hr_client.patch(
        f"/api/organization/employees/{emp_201.id}/",
        {"office": taz.id, "first_name": "Halima", "surname": "Soko-Edited", "sync_existing_attendance": True},
        format="json",
    )
    assert patch_201.status_code == 200
    emp_201.refresh_from_db()
    assert emp_201.office == taz
    assert emp_201.full_name == "Halima Soko-Edited"
    assert AttendanceDailySummary.objects.filter(employee=emp_201, office=taz).count() >= 1
    assert ExtractedAttendanceRecord.objects.filter(matched_employee=emp_201, resolved_office=taz).count() == 1

    # Bulk-update 202's Office to Tazara too
    bulk_res = hr_client.post(
        "/api/organization/employees/bulk-update/",
        {"employee_ids": [emp_202.id], "office": taz.id},
        format="json",
    )
    assert bulk_res.status_code == 200
    emp_202.refresh_from_db()
    assert emp_202.office == taz
    assert AttendanceDailySummary.objects.filter(employee=emp_202, office=taz).count() >= 1

    # Verify formula_breakdown is exposed on employee profile
    prof_201 = hr_client.get(f"/api/operations/employee-profile/{emp_201.id}/?start_date=2026-11-16&end_date=2026-11-17")
    assert prof_201.status_code == 200
    fb = prof_201.data["performance_summary"]["formula_breakdown"]
    assert "attendance_component" in fb
    assert "punctuality_component" in fb
    assert "completion_component" in fb

    # Now purge sample employees AS hr_user (whose own Employee profile was 000000002!)
    purge_res = hr_client.post("/api/organization/employees/purge-sample-data/", {}, format="json")
    assert purge_res.status_code == 200
    assert purge_res.data["deleted_count"] == 3
    assert set(purge_res.data["deleted_personnel"]) == {"000000001", "000000002", "000000015"}
    assert "neema.mwakasege" in purge_res.data["preserved_admin_logins"]
    assert "baraka.kileo" in purge_res.data["preserved_admin_logins"]

    # Confirm hr_user is NOT locked out and can still access protected endpoints!
    still_auth = hr_client.get("/api/organization/employees/")
    assert still_auth.status_code == 200

    # Re-upload the EXACT SAME previous PDF report (with default_office_id=Tazara for newly backfilled staff):
    # Must NOT return 409, must NOT touch/duplicate 201 & 202, and must ONLY import missing IDs 1, 2, 15!
    up2 = it_client.post(
        "/api/biometrics/reports/upload/",
        {
            "file": SimpleUploadedFile("tbc_real_nov_2026.pdf", real_pdf_bytes, content_type="application/pdf"),
            "default_office_id": str(taz.id),
        },
        format="multipart",
    )
    assert up2.status_code == 200
    bf = up2.data["backfill_result"]
    assert bf["newly_created_count"] == 3
    assert set(bf["newly_created_personnel"]) == {"1", "15", "2"}

    # Verify real employees 1, 2, 15 now exist with their real names from the PDF (and Tazara default office)
    real_1 = Employee.objects.get(personnel_no="1")
    real_2 = Employee.objects.get(personnel_no="2")
    real_15 = Employee.objects.get(personnel_no="15")
    assert "RealOne" in real_1.full_name
    assert "RealTwo" in real_2.full_name
    assert "RealFifteen" in real_15.full_name
    assert real_1.office == taz

    # Verify 201 was NEVER overwritten or duplicated — manual edit 'Halima Soko-Edited' is intact!
    assert Employee.objects.count() == 5
    emp_201.refresh_from_db()
    assert emp_201.full_name == "Halima Soko-Edited"
    assert emp_201.office == taz

    # Also verify CSV re-import with only_missing=true skips existing IDs and imports ONLY missing ID '305'
    csv_data = (
        "Personnel No.,First Name,Middle Name,Surname,Email,Phone,Office,Unit,Title\n"
        "201,ShouldNotOverwrite,,Name,,,Mikocheni,MARKETING,Officer\n"
        "305,Zainab,,Kondo,,,Tazara,SEC-HRM,HR Officer\n"
    ).encode("utf-8")
    csv_res = hr_client.post(
        "/api/organization/employees/import-excel/",
        {
            "file": SimpleUploadedFile("roster.csv", csv_data, content_type="text/csv"),
            "only_missing": "true",
        },
        format="multipart",
    )
    assert csv_res.status_code == 201
    assert csv_res.data["imported_count"] == 1
    assert csv_res.data["skipped_existing_count"] == 1
    emp_201.refresh_from_db()
    assert emp_201.full_name == "Halima Soko-Edited"
    assert Employee.objects.get(personnel_no="305").office == taz





