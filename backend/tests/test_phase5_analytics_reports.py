"""
Phase 5 Tests: Organizational Drill-Down Without Double Counting, Mikocheni vs Tazara Comparison,
and All 17 Institutional Reports + PDF, Excel, and CSV Exports.
"""
from datetime import date

import pytest

from apps.analytics.reports import REPORT_CATALOG
from apps.core.models import Role
from apps.operations.engine import recalculate_attendance_for_period
from tests.conftest import create_ready_role_user, make_authenticated_client


@pytest.mark.django_db
def test_directorate_aggregation_no_double_counting_and_all_17_reports(base_institution):
    mik = base_institution["org"]["mikocheni"]
    taz = base_institution["org"]["tazara"]
    units = base_institution["org"]["units"]
    sched_d = base_institution["schedules"]["SCHED_D"]

    _, hr_user = create_ready_role_user(
        personnel_no="000000601",
        first_name="Neema",
        surname="Admin",
        office=mik,
        unit=units["SEC-HRM"],
        schedule=sched_d,
        role_code=Role.HR_ADMIN,
    )
    dir_emp, _ = create_ready_role_user(
        personnel_no="000000602",
        first_name="Juma",
        surname="Director",
        office=mik,
        unit=units["DIR-TECH"],
        schedule=sched_d,
        role_code=Role.DIRECTOR,
        scoped_unit=units["DIR-TECH"],
    )
    units["DIR-TECH"].head_employee = dir_emp
    units["DIR-TECH"].save(update_fields=["head_employee"])

    # Employee inside nested TEAM-NETSEC -> belongs to TEAM-NETSEC, SEC-ICT, and DIR-TECH simultaneously!
    team_emp, _ = create_ready_role_user(
        personnel_no="000000603",
        first_name="Kelvin",
        surname="Lead",
        office=mik,
        unit=units["TEAM-NETSEC"],
        schedule=sched_d,
    )
    taz_emp, _ = create_ready_role_user(
        personnel_no="000000604",
        first_name="Daudi",
        surname="Tazara",
        office=taz,
        unit=units["SEC-PUB-RAD"],
        schedule=sched_d,
    )

    recalculate_attendance_for_period(
        start_date=date(2026, 11, 2),
        end_date=date(2026, 11, 4),
        employees=[dir_emp, team_emp, taz_emp],
    )

    hr_client = make_authenticated_client(hr_user)
    tech_res = hr_client.get(f"/api/analytics/overview/?year=2026&month=11&unit_id={units['DIR-TECH'].id}")
    assert tech_res.status_code == 200
    payload = tech_res.json()

    # DIR-TECH has exactly 2 distinct employees (dir_emp + team_emp) — zero double counting across section/team!
    assert payload["kpis"]["total_assigned_employees"] == 2
    assert payload["selected_unit"]["leader"]["personnel_no"] == "000000602"

    # Institutional overview compares both Mikocheni and Tazara
    inst_res = hr_client.get("/api/analytics/overview/?year=2026&month=11")
    assert inst_res.status_code == 200
    office_codes = {o["code"] for o in inst_res.json()["office_comparison"]}
    assert {"MIKOCHENI", "TAZARA"} <= office_codes

    # Verify all 17 institutional reports generate cleanly
    assert len(REPORT_CATALOG) == 17
    for item in REPORT_CATALOG:
        r_json = hr_client.get(
            f"/api/analytics/reports/generate/?report_code={item['code']}&year=2026&month=11&export_format=json"
        )
        assert r_json.status_code == 200, f"Report {item['code']} failed"
        assert r_json.json()["metadata"]["report_code"] == item["code"]

    # Verify PDF, Excel (.xlsx), and CSV binary exports
    r_pdf = hr_client.get("/api/analytics/reports/generate/?report_code=INSTITUTIONAL_MONTHLY&year=2026&month=11&export_format=pdf")
    assert r_pdf.status_code == 200
    assert r_pdf.content.startswith(b"%PDF-")

    r_xlsx = hr_client.get("/api/analytics/reports/generate/?report_code=OFFICE_COMPARISON&year=2026&month=11&export_format=xlsx")
    assert r_xlsx.status_code == 200
    assert r_xlsx.content[:2] == b"PK"  # Valid ZIP/OOXML xlsx header

    r_csv = hr_client.get("/api/analytics/reports/generate/?report_code=BIOMETRIC_DATA_QUALITY&year=2026&month=11&export_format=csv")
    assert r_csv.status_code == 200
    assert b"TANZANIA BROADCASTING CORPORATION" in r_csv.content
