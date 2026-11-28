"""
Phase 2 Tests: Configurable Schedule Templates A/B/C/D, Effective-Dated Mid-Month Schedule Changes,
Weekly Shift Revisions Without Retroactive Overwrite, Turnaround Conflict Confirmation, and Copy Week.
"""
from datetime import date

import pytest

from apps.core.models import Role
from apps.schedules.models import ScheduleAssignment, WeeklyShiftAssignment
from apps.schedules.services import resolve_employee_schedule_for_date
from tests.conftest import create_ready_role_user, make_authenticated_client


@pytest.mark.django_db
def test_mid_month_schedule_change_preserves_earlier_days(base_institution):
    mik = base_institution["org"]["mikocheni"]
    ict = base_institution["org"]["units"]["SEC-ICT"]
    sched_d = base_institution["schedules"]["SCHED_D"]
    sched_a = base_institution["schedules"]["SCHED_A"]

    emp, _ = create_ready_role_user(
        personnel_no="000000401",
        first_name="Lulu",
        surname="Mbwana",
        office=mik,
        unit=ict,
        schedule=sched_d,
    )
    # Set initial effective date at start of month
    ScheduleAssignment.objects.filter(employee=emp).update(effective_from=date(2026, 11, 1))

    # Change schedule effective Wednesday 2026-11-11
    ScheduleAssignment.assign_schedule(
        employee=emp,
        schedule=sched_a,
        effective_from=date(2026, 11, 11),
        reason="Moved to morning technical shift mid-month",
    )

    # Monday Nov 9 & Tuesday Nov 10 MUST still resolve to SCHED_D!
    assert resolve_employee_schedule_for_date(emp, date(2026, 11, 9))["schedule"].code == "SCHED_D"
    assert resolve_employee_schedule_for_date(emp, date(2026, 11, 10))["schedule"].code == "SCHED_D"
    # Wednesday Nov 11 resolves to SCHED_A!
    assert resolve_employee_schedule_for_date(emp, date(2026, 11, 11))["schedule"].code == "SCHED_A"


@pytest.mark.django_db
def test_weekly_shift_wednesday_revision_and_overnight_conflict_guard(base_institution):
    mik = base_institution["org"]["mikocheni"]
    ict = base_institution["org"]["units"]["SEC-ICT"]
    sched_a = base_institution["schedules"]["SCHED_A"]
    sched_b = base_institution["schedules"]["SCHED_B"]
    sched_c = base_institution["schedules"]["SCHED_C"]

    _, coord_user = create_ready_role_user(
        personnel_no="000000410",
        first_name="Hamisi",
        surname="Kondo",
        office=mik,
        unit=ict,
        schedule=sched_a,
        role_code=Role.SHIFT_COORDINATOR,
        scoped_unit=ict,
    )
    tech_emp, _ = create_ready_role_user(
        personnel_no="000000411",
        first_name="Grace",
        surname="Sanga",
        office=mik,
        unit=ict,
        schedule=sched_a,
    )

    client = make_authenticated_client(coord_user)
    # Bulk assign Mon Nov 2, Tue Nov 3, Wed Nov 4 to Morning Shift A
    bulk = client.post(
        "/api/schedules/weekly-assignments/bulk-assign/",
        {
            "employees": [tech_emp.id],
            "dates": ["2026-11-02", "2026-11-03", "2026-11-04"],
            "assignment_type": "SHIFT",
            "schedule": sched_a.id,
        },
        format="json",
    )
    assert bulk.status_code == 201

    # Change ONLY Wednesday Nov 4 to Overnight Shift C
    wed = client.post(
        "/api/schedules/weekly-assignments/",
        {
            "employee": tech_emp.id,
            "shift_date": "2026-11-04",
            "assignment_type": "TEMP_CHANGE",
            "schedule": sched_c.id,
            "notes": "Emergency transmitter overnight coverage",
        },
        format="json",
    )
    assert wed.status_code == 201
    assert wed.json()["revision_number"] == 2

    # Confirm Monday & Tuesday were NOT overwritten
    mon_rec = WeeklyShiftAssignment.objects.get(employee=tech_emp, shift_date=date(2026, 11, 2))
    tue_rec = WeeklyShiftAssignment.objects.get(employee=tech_emp, shift_date=date(2026, 11, 3))
    assert mon_rec.schedule == sched_a and mon_rec.revision_number == 1
    assert tue_rec.schedule == sched_a and tue_rec.revision_number == 1

    # Attempting to assign Morning Shift A (06:00) on Thursday Nov 5 right after Wed Night Shift C (22:00-06:00)
    # MUST return 409 Conflict requiring explicit confirmation!
    conflict_res = client.post(
        "/api/schedules/weekly-assignments/",
        {
            "employee": tech_emp.id,
            "shift_date": "2026-11-05",
            "assignment_type": "SHIFT",
            "schedule": sched_a.id,
        },
        format="json",
    )
    assert conflict_res.status_code == 409
    assert conflict_res.json()["requires_confirmation"] is True

    # Confirming explicitly succeeds or assigning Afternoon Shift B (8h rest) succeeds without conflict
    ok_res = client.post(
        "/api/schedules/weekly-assignments/",
        {
            "employee": tech_emp.id,
            "shift_date": "2026-11-05",
            "assignment_type": "SHIFT",
            "schedule": sched_b.id,
        },
        format="json",
    )
    assert ok_res.status_code == 201
