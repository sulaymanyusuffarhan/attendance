"""
Organization services: TBC official organogram seeding, lineage resolution, employee provisioning, and Excel import/export.
"""
from datetime import date
from io import BytesIO
from typing import Optional

import openpyxl
from django.db import transaction
from django.utils import timezone

from apps.core.models import (
    Office,
    Role,
    User,
    UserRole,
    generate_temporary_password,
    generate_unique_username,
)

from .models import (
    DepartmentAlias,
    Employee,
    EmployeeAssignment,
    OrganizationalPosition,
    OrganizationalRelationship,
    OrganizationalUnit,
)


def resolve_unit_lineage(unit: OrganizationalUnit) -> tuple[Optional[OrganizationalUnit], Optional[OrganizationalUnit], Optional[OrganizationalUnit]]:
    """
    Given any OrganizationalUnit at any depth, identify:
      - directorate_or_unit (DIRECTORATE or independent UNIT)
      - section (SECTION, if applicable)
      - subsection (SUBSECTION or TEAM, if applicable)
    Supports optional or missing hierarchy levels cleanly.
    """
    chain = unit.get_ancestors() + [unit]
    directorate = None
    section = None
    subsection = None
    for node in chain:
        if node.unit_type in {"DIRECTORATE", "UNIT"} and directorate is None:
            directorate = node
        elif node.unit_type == "SECTION" and section is None:
            section = node
        elif node.unit_type in {"SUBSECTION", "TEAM"}:
            subsection = node
    return directorate, section, subsection


@transaction.atomic
def create_employee_and_account(
    *,
    personnel_no: str,
    first_name: str,
    middle_name: str = "",
    surname: str,
    official_email: str = "",
    phone_number: str = "",
    office: Office,
    primary_unit: OrganizationalUnit,
    job_title: str,
    position: Optional[OrganizationalPosition] = None,
    reporting_manager: Optional[Employee] = None,
    employment_status: str = "ACTIVE",
    default_schedule=None,
    assignment_effective_date: Optional[date] = None,
    actor: Optional[User] = None,
    custom_username: Optional[str] = None,
) -> tuple[Employee, str]:
    eff_date = assignment_effective_date or timezone.localdate()
    directorate, section, subsection = resolve_unit_lineage(primary_unit)

    username = (
        custom_username.strip().lower()
        if custom_username
        else generate_unique_username(first_name, surname)
    )
    temp_password = generate_temporary_password()
    full_name = " ".join(p for p in [first_name.strip(), middle_name.strip(), surname.strip()] if p)

    user = User.objects.create_user(
        username=username,
        password=temp_password,
        email=official_email,
        full_name=full_name,
        is_active=(employment_status != "INACTIVE"),
        must_change_password=True,
    )
    emp_role = Role.objects.filter(code=Role.EMPLOYEE).first()
    if emp_role:
        UserRole.objects.get_or_create(
            user=user,
            role=emp_role,
            defaults={"is_active": True, "assigned_by": actor},
        )

    employee = Employee.objects.create(
        personnel_no=str(personnel_no).strip(),
        user=user,
        first_name=first_name.strip(),
        middle_name=middle_name.strip(),
        surname=surname.strip(),
        official_email=official_email.strip(),
        phone_number=phone_number.strip(),
        office=office,
        primary_unit=primary_unit,
        directorate=directorate,
        section=section,
        subsection=subsection,
        job_title=job_title.strip(),
        position=position,
        reporting_manager=reporting_manager,
        employment_status=employment_status,
        default_schedule=default_schedule,
        assignment_effective_date=eff_date,
    )

    EmployeeAssignment.objects.create(
        employee=employee,
        office=office,
        organizational_unit=primary_unit,
        position=position,
        job_title=job_title.strip(),
        reporting_manager=reporting_manager,
        effective_from=eff_date,
        is_primary=True,
        change_reason="Initial employee registration",
        recorded_by=actor,
    )

    if default_schedule is not None:
        from apps.schedules.models import ScheduleAssignment

        ScheduleAssignment.objects.create(
            employee=employee,
            schedule=default_schedule,
            effective_from=eff_date,
            assigned_by=actor,
            reason="Initial schedule assignment",
        )

    return employee, temp_password


@transaction.atomic
def transfer_employee(
    *,
    employee: Employee,
    new_office: Office,
    new_unit: OrganizationalUnit,
    new_job_title: Optional[str] = None,
    new_position: Optional[OrganizationalPosition] = None,
    new_manager: Optional[Employee] = None,
    effective_from: Optional[date] = None,
    change_reason: str = "Department/Office transfer",
    actor: Optional[User] = None,
) -> Employee:
    eff = effective_from or timezone.localdate()
    directorate, section, subsection = resolve_unit_lineage(new_unit)
    job_title = new_job_title or employee.job_title

    EmployeeAssignment.record_transfer(
        employee=employee,
        office=new_office,
        unit=new_unit,
        job_title=job_title,
        position=new_position or employee.position,
        reporting_manager=new_manager if new_manager is not None else employee.reporting_manager,
        effective_from=eff,
        change_reason=change_reason,
        actor=actor,
    )

    employee.office = new_office
    employee.primary_unit = new_unit
    employee.directorate = directorate
    employee.section = section
    employee.subsection = subsection
    employee.job_title = job_title
    if new_position is not None:
        employee.position = new_position
    if new_manager is not None:
        employee.reporting_manager = new_manager
    employee.assignment_effective_date = eff
    employee.save()
    return employee


def generate_employee_import_template_bytes() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "TBC_Employee_Import"
    headers = [
        "Personnel_No",
        "First_Name",
        "Middle_Name",
        "Surname",
        "Official_Email",
        "Phone_Number",
        "Office_Code",
        "Unit_Code",
        "Job_Title",
        "Schedule_Code",
        "Effective_Date_YYYY_MM_DD",
    ]
    ws.append(headers)
    ws.append(
        [
            "000000101",
            "Amina",
            "Juma",
            "Mwakasege",
            "amina.mwakasege@tbc.go.tz",
            "+255712000101",
            "MIKOCHENI",
            "SEC-ICT",
            "Systems Analyst",
            "SCHED_D",
            "2026-11-01",
        ]
    )
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


OFFICIAL_ORGANOGRAM_SPEC = [
    # (code, name, unit_type, parent_code, is_official)
    ("TBC-BOARD", "Board of Directors", "BOARD", None, True),
    ("TBC-DG", "Director General", "EXECUTIVE", "TBC-BOARD", True),
    # Units and Directorates reporting directly to DG
    ("UNIT-LEGAL", "Legal Services Unit", "UNIT", "TBC-DG", True),
    ("DIR-HRMA", "Human Resource Management and Administration Directorate", "DIRECTORATE", "TBC-DG", True),
    ("UNIT-AUDIT", "Internal Audit Unit", "UNIT", "TBC-DG", True),
    ("UNIT-FINANCE", "Finance and Accounts Unit", "UNIT", "TBC-DG", True),
    ("UNIT-PR", "Public Relations and Communication Unit", "UNIT", "TBC-DG", True),
    ("UNIT-PMU", "Procurement Management Unit", "UNIT", "TBC-DG", True),
    ("UNIT-PLAN", "Planning and Investment Unit", "UNIT", "TBC-DG", True),
    ("UNIT-DIGITAL", "Digital Convergence Unit", "UNIT", "TBC-DG", True),
    ("UNIT-LIBRARY", "Library Services Unit", "UNIT", "TBC-DG", True),
    # Core Operational Directorates
    ("DIR-TECH", "Technical Services Directorate", "DIRECTORATE", "TBC-DG", True),
    ("DIR-NEWS", "News and Current Affairs Directorate", "DIRECTORATE", "TBC-DG", True),
    ("DIR-TV", "Television Services Directorate", "DIRECTORATE", "TBC-DG", True),
    ("DIR-RADIO", "Radio Services Directorate", "DIRECTORATE", "TBC-DG", True),
    ("DIR-SALES", "Sales and Marketing Directorate", "DIRECTORATE", "TBC-DG", True),
    # Official Sections under HRMA
    ("SEC-HRM", "Human Resource Management Section", "SECTION", "DIR-HRMA", True),
    ("SEC-ADMIN", "Administration Section", "SECTION", "DIR-HRMA", True),
    # Official Sections under Technical Services Directorate
    ("SEC-TRANS", "Transmission Section", "SECTION", "DIR-TECH", True),
    ("SEC-STUDIO", "Studio Services Section", "SECTION", "DIR-TECH", True),
    ("SEC-ICT", "ICT Services Section", "SECTION", "DIR-TECH", True),
    # Official Sections under News and Current Affairs Directorate
    ("SEC-TV-ED", "Television Editorial Section", "SECTION", "DIR-NEWS", True),
    ("SEC-RAD-ED", "Radio Editorial Section", "SECTION", "DIR-NEWS", True),
    # Official Sections under Television Services Directorate
    ("SEC-PUB-TV", "Public Services Television Section", "SECTION", "DIR-TV", True),
    ("SEC-COM-TV", "Commercial Services Television Section", "SECTION", "DIR-TV", True),
    # Official Sections under Radio Services Directorate
    ("SEC-PUB-RAD", "Public Services Radio Section", "SECTION", "DIR-RADIO", True),
    ("SEC-COM-RAD", "Commercial Services Radio Section", "SECTION", "DIR-RADIO", True),
    # Official Sections under Sales and Marketing Directorate
    ("SEC-SALES", "Sales Section", "SECTION", "DIR-SALES", True),
    ("SEC-MKT", "Marketing Section", "SECTION", "DIR-SALES", True),
    # Initial Flexible Operational Subdivisions (NOT part of official organogram)
    ("TEAM-NETSEC", "Network and Security Team", "TEAM", "SEC-ICT", False),
    ("TEAM-BCAST", "Broadcasting Systems Team", "TEAM", "SEC-TRANS", False),
]

INITIAL_ALIASES = [
    ("NEWS & C. AFFAIRS", "DIR-NEWS", "PROPOSED"),
    ("RADIO SERVICES", "DIR-RADIO", "PROPOSED"),
    ("MARKETING", "DIR-SALES", "PROPOSED"),
    ("LIBRARY", "UNIT-LIBRARY", "PROPOSED"),
    ("ICT SERVICES", "SEC-ICT", "CONFIRMED"),
    ("ICT", "SEC-ICT", "CONFIRMED"),
    ("TRANSMISSION", "SEC-TRANS", "CONFIRMED"),
    ("STUDIO SERVICES", "SEC-STUDIO", "CONFIRMED"),
    ("TV SERVICES", "DIR-TV", "CONFIRMED"),
    ("HR & ADMIN", "DIR-HRMA", "CONFIRMED"),
    ("FINANCE", "UNIT-FINANCE", "CONFIRMED"),
]


@transaction.atomic
def seed_official_tbc_structure():
    mikocheni, _ = Office.objects.update_or_create(
        code="MIKOCHENI",
        defaults={
            "name": "TBC Mikocheni Office (Broadcasting House)",
            "city": "Dar es Salaam",
            "region": "Dar es Salaam",
            "address": "Ali Hassan Mwinyi / New Bagamoyo Road, Mikocheni, Dar es Salaam",
            "device_identifiers": ["ZK-MIK-01", "ZK-MIK-02"],
            "is_active": True,
        },
    )
    tazara, _ = Office.objects.update_or_create(
        code="TAZARA",
        defaults={
            "name": "TBC Tazara Office (Nyerere Road)",
            "city": "Dar es Salaam",
            "region": "Dar es Salaam",
            "address": "Nyerere Road, Tazara, Dar es Salaam",
            "device_identifiers": ["ZK-TAZ-01", "ZK-TAZ-02"],
            "is_active": True,
        },
    )

    unit_map: dict[str, OrganizationalUnit] = {}
    for code, name, unit_type, parent_code, is_official in OFFICIAL_ORGANOGRAM_SPEC:
        parent = unit_map.get(parent_code) if parent_code else None
        default_office = tazara if code in {"DIR-RADIO", "SEC-PUB-RAD", "SEC-COM-RAD", "UNIT-LIBRARY"} else mikocheni
        unit, _ = OrganizationalUnit.objects.update_or_create(
            code=code,
            defaults={
                "name": name,
                "unit_type": unit_type,
                "parent": parent,
                "is_official_organogram": is_official,
                "default_office": default_office,
                "effective_from": date(2026, 1, 1),
                "is_archived": False,
            },
        )
        unit_map[code] = unit
        if parent is not None:
            OrganizationalRelationship.objects.get_or_create(
                parent_unit=parent,
                child_unit=unit,
                relationship_type="REPORTING" if is_official else "OPERATIONAL_SUBDIVISION",
                defaults={"effective_from": date(2026, 1, 1)},
            )

    for source_label, unit_code, alias_status in INITIAL_ALIASES:
        unit = unit_map.get(unit_code)
        DepartmentAlias.objects.get_or_create(
            source_label=source_label,
            defaults={
                "organizational_unit": unit,
                "status": alias_status,
                "notes": "Initial TBC ZKTeco department reconciliation mapping.",
            },
        )

    return {"mikocheni": mikocheni, "tazara": tazara, "units": unit_map}


def sync_unit_leader_role(
    unit: OrganizationalUnit,
    *,
    previous_head_id: Optional[int] = None,
    actor: Optional[User] = None,
) -> None:
    """
    Automatically synchronizes scoped leadership RBAC roles (TEAM_LEAD for operational
    SUBSECTION/TEAM, SECTION_MANAGER for SECTION, DIRECTOR for DIRECTORATE/UNIT) whenever
    a unit's head_employee / Team Lead is assigned or updated.
    """
    role_code_by_type = {
        "TEAM": Role.TEAM_LEAD,
        "SUBSECTION": Role.TEAM_LEAD,
        "SECTION": Role.SECTION_MANAGER,
        "DIRECTORATE": Role.DIRECTOR,
        "UNIT": Role.DIRECTOR,
    }
    target_role_code = role_code_by_type.get(unit.unit_type)
    if not target_role_code:
        return

    role_obj = Role.objects.filter(code=target_role_code).first()
    if not role_obj:
        return

    if previous_head_id and previous_head_id != unit.head_employee_id:
        prev_emp = Employee.objects.filter(pk=previous_head_id).first()
        if prev_emp and prev_emp.user_id:
            UserRole.objects.filter(
                user_id=prev_emp.user_id,
                role=role_obj,
                organizational_unit=unit,
                is_active=True,
            ).update(is_active=False)

    if unit.head_employee_id:
        head_emp = Employee.objects.select_related("user").filter(pk=unit.head_employee_id).first()
        if head_emp and head_emp.user_id:
            ur, created = UserRole.objects.get_or_create(
                user=head_emp.user,
                role=role_obj,
                organizational_unit=unit,
                defaults={"is_active": True, "assigned_by": actor},
            )
            if not created and not ur.is_active:
                ur.is_active = True
                ur.assigned_by = actor
                ur.save(update_fields=["is_active", "assigned_by"])

