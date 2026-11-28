"""
Phase 1 Tests: Institutional Organogram, Arbitrary-Depth Operational Subdivisions,
Employee Provisioning, Username Normalization, First-Login Password Enforcement, Excel Import, and Transfers.
"""
from datetime import date
from io import BytesIO

import openpyxl
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.core.models import Role
from apps.organization.models import Employee, EmployeeAssignment, OrganizationalUnit
from apps.organization.services import create_employee_and_account, transfer_employee
from tests.conftest import create_ready_role_user, make_authenticated_client


@pytest.mark.django_db
def test_official_organogram_and_arbitrary_depth_subdivisions(base_institution):
    units = base_institution["org"]["units"]
    assert units["TBC-BOARD"].is_official_organogram is True
    assert units["TBC-DG"].parent == units["TBC-BOARD"]
    assert units["DIR-TECH"].parent == units["TBC-DG"]
    assert units["SEC-ICT"].parent == units["DIR-TECH"]
    assert units["TEAM-NETSEC"].is_official_organogram is False

    # Create deep operational hierarchy (6 levels below SEC-ICT) — no hardcoded depth limit!
    parent = units["TEAM-NETSEC"]
    for depth in range(1, 5):
        parent = OrganizationalUnit.objects.create(
            code=f"SUB-DEPTH-{depth}",
            name=f"Operational Sub-Team Level {depth}",
            unit_type="TEAM",
            parent=parent,
            is_official_organogram=False,
        )
    desc_ids = units["DIR-TECH"].get_descendant_ids()
    assert parent.id in desc_ids


@pytest.mark.django_db
def test_username_normalization_unique_temp_passwords_and_first_login_guard(base_institution):
    mik = base_institution["org"]["mikocheni"]
    ict = base_institution["org"]["units"]["SEC-ICT"]
    sched_d = base_institution["schedules"]["SCHED_D"]

    emp1, pwd1 = create_employee_and_account(
        personnel_no="000000201",
        first_name="John",
        surname="Doe",
        office=mik,
        primary_unit=ict,
        job_title="Network Engineer",
        default_schedule=sched_d,
    )
    emp2, pwd2 = create_employee_and_account(
        personnel_no="000000202",
        first_name="JOHN",
        surname="Doe",
        office=mik,
        primary_unit=ict,
        job_title="Systems Engineer",
        default_schedule=sched_d,
    )

    assert emp1.user.username == "john.doe"
    assert emp2.user.username == "john.doe2"
    assert pwd1 != pwd2  # Never one shared default password!
    assert emp1.user.must_change_password is True

    # Before changing temporary password, operational endpoints are blocked with 403 PASSWORD_CHANGE_REQUIRED
    client = make_authenticated_client(emp1.user)
    blocked = client.get("/api/operations/employee-profile/")
    assert blocked.status_code == 403
    assert blocked.json()["code"] == "PASSWORD_CHANGE_REQUIRED"

    # Change temporary password -> unlocks access
    changed = client.post(
        "/api/auth/change-password/",
        {"current_password": pwd1, "new_password": "NewSecurePassword@2026!"},
        format="json",
    )
    assert changed.status_code == 200
    assert changed.json()["user"]["must_change_password"] is False

    client.credentials(HTTP_AUTHORIZATION=f"Bearer {changed.json()['access']}")
    allowed = client.get("/api/operations/employee-profile/")
    assert allowed.status_code == 200
    assert allowed.json()["employee"]["personnel_no"] == "000000201"


@pytest.mark.django_db
def test_employee_transfer_preserves_historical_assignments_and_excel_import(base_institution):
    mik = base_institution["org"]["mikocheni"]
    taz = base_institution["org"]["tazara"]
    units = base_institution["org"]["units"]
    sched_d = base_institution["schedules"]["SCHED_D"]

    _, hr_user = create_ready_role_user(
        personnel_no="000000300",
        first_name="Asha",
        surname="Mrema",
        office=mik,
        unit=units["SEC-HRM"],
        schedule=sched_d,
        role_code=Role.HR_ADMIN,
    )

    emp, _ = create_employee_and_account(
        personnel_no="000000301",
        first_name="Peter",
        surname="Kimaro",
        office=mik,
        primary_unit=units["SEC-ICT"],
        job_title="ICT Officer",
        default_schedule=sched_d,
        assignment_effective_date=date(2026, 1, 1),
    )
    transfer_employee(
        employee=emp,
        new_office=taz,
        new_unit=units["SEC-PUB-RAD"],
        new_job_title="Broadcast IT Specialist",
        effective_from=date(2026, 11, 10),
        change_reason="Transferred from Mikocheni ICT to Tazara Radio Services",
        actor=hr_user,
    )

    history = list(EmployeeAssignment.objects.filter(employee=emp).order_by("effective_from"))
    assert len(history) == 2
    assert history[0].office == mik
    assert history[0].effective_to == date(2026, 11, 9)
    assert history[1].office == taz
    assert history[1].effective_from == date(2026, 11, 10)
    assert history[1].effective_to is None

    # Test Excel import endpoint
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Personnel_No", "First_Name", "Middle_Name", "Surname", "Email", "Phone", "Office", "Unit", "Title", "Schedule", "EffDate"])
    ws.append(["000000399", "Zainab", "H.", "Hassan", "zainab@tbc.local", "", "TAZARA", "UNIT-LIBRARY", "Librarian", "SCHED_D", "2026-11-01"])
    buf = BytesIO()
    wb.save(buf)

    hr_client = make_authenticated_client(hr_user)
    upload = SimpleUploadedFile(
        "import.xlsx",
        buf.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    res = hr_client.post("/api/organization/employees/import-excel/", {"file": upload}, format="multipart")
    assert res.status_code == 201
    assert res.json()["imported_count"] == 1
    assert Employee.objects.filter(personnel_no="000000399").exists()
