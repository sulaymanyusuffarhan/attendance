"""
Phase 6 Security & Acceptance Tests:
- Employee blocked from viewing another employee's attendance profile (403)
- Section manager blocked from viewing unrelated section analytics or modifying shifts outside scope (403)
- IT Administrator blocked from approving HR attendance exceptions (403)
- Session revocation on password reset invalidates previously issued JWT tokens (401)
- Account lockout after repeated failed logins (423)
- Immutable AuditLog protection against deletion
"""
import pytest
from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from rest_framework.test import APIClient

from apps.core.models import AuditLog, Role
from apps.core.services import record_audit
from apps.operations.models import AttendanceExceptionRequest
from tests.conftest import create_ready_role_user, make_authenticated_client


@pytest.mark.django_db
def test_strict_rbac_and_organizational_scoping_boundaries(base_institution):
    mik = base_institution["org"]["mikocheni"]
    taz = base_institution["org"]["tazara"]
    units = base_institution["org"]["units"]
    sched_d = base_institution["schedules"]["SCHED_D"]

    emp_a, user_a = create_ready_role_user(
        personnel_no="000000701",
        first_name="Alice",
        surname="Staff",
        office=mik,
        unit=units["SEC-ICT"],
        schedule=sched_d,
    )
    emp_b, _ = create_ready_role_user(
        personnel_no="000000702",
        first_name="Bob",
        surname="Staff",
        office=taz,
        unit=units["SEC-PUB-RAD"],
        schedule=sched_d,
    )
    _, ict_mgr_user = create_ready_role_user(
        personnel_no="000000703",
        first_name="Halima",
        surname="Manager",
        office=mik,
        unit=units["SEC-ICT"],
        schedule=sched_d,
        role_code=Role.SECTION_MANAGER,
        scoped_unit=units["SEC-ICT"],
    )
    _, it_admin_user = create_ready_role_user(
        personnel_no="000000704",
        first_name="Baraka",
        surname="ITAdmin",
        office=mik,
        unit=units["SEC-ICT"],
        schedule=sched_d,
        role_code=Role.IT_ADMIN,
    )

    # 1. Employee A cannot view Employee B's attendance profile
    client_a = make_authenticated_client(user_a)
    assert client_a.get(f"/api/operations/employee-profile/{emp_a.id}/").status_code == 200
    assert client_a.get(f"/api/operations/employee-profile/{emp_b.id}/").status_code == 403

    # 2. ICT Section Manager can access SEC-ICT analytics, but is blocked from SEC-PUB-RAD (403) and from modifying Bob's shifts (403)
    mgr_client = make_authenticated_client(ict_mgr_user)
    assert mgr_client.get(f"/api/analytics/overview/?unit_id={units['SEC-ICT'].id}").status_code == 200
    assert mgr_client.get(f"/api/analytics/overview/?unit_id={units['SEC-PUB-RAD'].id}").status_code == 403
    unauth_shift = mgr_client.post(
        "/api/schedules/weekly-assignments/",
        {
            "employee": emp_b.id,
            "shift_date": "2026-11-09",
            "assignment_type": "SHIFT",
            "schedule": sched_d.id,
        },
        format="json",
    )
    assert unauth_shift.status_code == 403

    # 3. IT Administrator CANNOT approve HR attendance exceptions (Section 8B explicit rule!)
    exc = AttendanceExceptionRequest.objects.create(
        employee=emp_a,
        submitted_by=user_a,
        reason_category="LATE_ARRIVAL",
        start_date="2026-11-09",
        end_date="2026-11-09",
        description="Traffic delay due to road closure.",
        status="SUBMITTED",
    )
    it_client = make_authenticated_client(it_admin_user)
    it_approve = it_client.post(
        f"/api/operations/exceptions/{exc.id}/decide/",
        {"decision": "APPROVED", "remarks": "Attempted IT approval"},
        format="json",
    )
    assert it_approve.status_code == 403


@pytest.mark.django_db
def test_session_invalidation_account_lockout_and_immutable_audit_log(base_institution):
    mik = base_institution["org"]["mikocheni"]
    units = base_institution["org"]["units"]
    sched_d = base_institution["schedules"]["SCHED_D"]

    _, sys_user = create_ready_role_user(
        personnel_no="000000750",
        first_name="Sys",
        surname="Admin",
        office=mik,
        unit=units["SEC-ICT"],
        schedule=sched_d,
        role_code=Role.SYSTEM_ADMIN,
    )
    _, target_user = create_ready_role_user(
        personnel_no="000000751",
        first_name="Mariam",
        surname="User",
        office=mik,
        unit=units["SEC-ICT"],
        schedule=sched_d,
        password="InitialValidPassword@123",
    )

    # Issued token works before reset
    target_client = make_authenticated_client(target_user)
    assert target_client.get("/api/auth/me/").status_code == 200

    # Admin resets password -> old JWT token MUST immediately fail with 401!
    admin_client = make_authenticated_client(sys_user)
    reset_res = admin_client.post(f"/api/core/users/{target_user.id}/reset-password/")
    assert reset_res.status_code == 200
    assert target_client.get("/api/auth/me/").status_code == 401

    # Repeated failed logins trigger 423 account lockout
    anon = APIClient()
    for _ in range(5):
        r = anon.post(
            "/api/auth/login/",
            {"username": target_user.username, "password": "WrongPassword!"},
            format="json",
        )
        assert r.status_code == 401

    locked_res = anon.post(
        "/api/auth/login/",
        {"username": target_user.username, "password": "WrongPassword!"},
        format="json",
    )
    assert locked_res.status_code == 423

    # Audit log immutability
    log_entry = record_audit(actor=sys_user, action="SECURITY_TEST", module="SECURITY")
    with pytest.raises(DjangoPermissionDenied):
        log_entry.delete()
    assert AuditLog.objects.filter(pk=log_entry.pk).exists()
