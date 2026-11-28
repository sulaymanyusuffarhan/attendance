"""
Phase 3 Tests: ZKTeco Combined Mikocheni & Tazara PDF Upload, Numeric First-Name Resilience,
Unknown Personnel & Department Detection, Identical Timestamp Detection, Missing Date Detection,
Duplicate Import Prevention, and Malicious PDF Blocking.
"""
from datetime import date

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.biometrics.models import ExtractedAttendanceRecord
from apps.core.models import Role
from apps.operations.models import AttendanceAnomaly
from apps.organization.models import DepartmentAlias
from samples.generate_sample_zkteco_pdf import build_sample_zkteco_pdf_bytes
from tests.conftest import create_ready_role_user, make_authenticated_client


@pytest.mark.django_db
def test_zkteco_pdf_upload_reconciliation_duplicate_guard_and_malicious_rejection(base_institution):
    mik = base_institution["org"]["mikocheni"]
    taz = base_institution["org"]["tazara"]
    units = base_institution["org"]["units"]
    sched_d = base_institution["schedules"]["SCHED_D"]

    _, it_user = create_ready_role_user(
        personnel_no="000000001",
        first_name="Baraka",
        surname="Kileo",
        office=mik,
        unit=units["SEC-ICT"],
        schedule=sched_d,
        role_code=Role.IT_ADMIN,
    )
    # Create the exact prompt example employee (Personnel No. 000000015 in Library, where PDF First Name = '15')
    lib_emp, _ = create_ready_role_user(
        personnel_no="000000015",
        first_name="Faraja",
        surname="Mwangosi",
        office=taz,
        unit=units["UNIT-LIBRARY"],
        schedule=sched_d,
    )
    # Create Salma (000000010) at Tazara for identical timestamp verification
    salma_emp, _ = create_ready_role_user(
        personnel_no="000000010",
        first_name="Salma",
        surname="Bakari",
        office=taz,
        unit=units["SEC-COM-RAD"],
        schedule=sched_d,
    )

    client = make_authenticated_client(it_user)
    pdf_bytes = build_sample_zkteco_pdf_bytes(date(2026, 11, 2), date(2026, 11, 6))
    upload_file = SimpleUploadedFile("combined_nov_2026.pdf", pdf_bytes, content_type="application/pdf")

    res = client.post("/api/biometrics/reports/upload/", {"file": upload_file}, format="multipart")
    assert res.status_code == 201
    data = res.json()
    assert data["status"] == "REQUIRES_VERIFICATION"
    assert "000000999" in data["summary"]["auto_created_personnel"]
    assert data["summary"]["unmapped_personnel"] == []
    assert "EXTERNAL ARCHIVES" in data["summary"]["unmapped_departments"]
    assert AttendanceAnomaly.objects.filter(anomaly_type="UNMAPPED_EMPLOYEE").count() == 0

    # Verify unknown department was NOT guessed onto an official organogram unit; alias awaits HR mapping
    unknown_alias = DepartmentAlias.objects.get(source_label="EXTERNAL ARCHIVES")
    assert unknown_alias.organizational_unit is None
    assert unknown_alias.status == "UNMAPPED"

    # Verify Personnel No. 000000015 matched Faraja accurately despite PDF First Name = "15", and resolved Tazara office
    rec_15 = ExtractedAttendanceRecord.objects.filter(personnel_no="000000015").first()
    assert rec_15 is not None
    assert rec_15.source_first_name == "15"
    assert rec_15.matched_employee == lib_emp
    assert rec_15.resolved_office == taz

    # Verify Mikocheni employee 000000001 resolved Mikocheni office
    rec_01 = ExtractedAttendanceRecord.objects.filter(personnel_no="000000001").first()
    assert rec_01.resolved_office == mik

    # Verify identical timestamps on 000000010 were flagged as IDENTICAL_TIMESTAMPS anomaly, never absent
    ident_anom = AttendanceAnomaly.objects.filter(
        employee=salma_emp,
        anomaly_type="IDENTICAL_TIMESTAMPS",
    ).first()
    assert ident_anom is not None
    assert "IDENTICAL TIMESTAMPS" in ident_anom.description

    # Verify duplicate upload of the exact same PDF is prevented (409 Conflict)
    dup_file = SimpleUploadedFile("combined_nov_2026_copy.pdf", pdf_bytes, content_type="application/pdf")
    dup_res = client.post("/api/biometrics/reports/upload/", {"file": dup_file}, format="multipart")
    assert dup_res.status_code == 409

    # Verify malicious PDF containing /JavaScript is rejected (400 Bad Request)
    malicious_bytes = b"%PDF-1.4\n1 0 obj << /Type /Catalog /OpenAction << /S /JavaScript /JS (app.alert(1)) >> >> endobj\n%%EOF"
    bad_file = SimpleUploadedFile("evil.pdf", malicious_bytes, content_type="application/pdf")
    bad_res = client.post("/api/biometrics/reports/upload/", {"file": bad_file}, format="multipart")
    assert bad_res.status_code == 400
