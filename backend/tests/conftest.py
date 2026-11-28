import pytest
from rest_framework.test import APIClient

from apps.core.models import Role, User, UserRole
from apps.core.services import ensure_rbac_seeded
from apps.organization.services import create_employee_and_account, seed_official_tbc_structure
from apps.schedules.models import seed_default_schedules_and_holidays


@pytest.fixture
def base_institution(db):
    ensure_rbac_seeded()
    org = seed_official_tbc_structure()
    schedules = seed_default_schedules_and_holidays()
    return {"org": org, "schedules": schedules}


def make_authenticated_client(user: User) -> APIClient:
    from apps.core.authentication import issue_tokens_for_user

    client = APIClient()
    tokens = issue_tokens_for_user(user)
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
    return client


def create_ready_role_user(
    *,
    personnel_no: str,
    first_name: str,
    surname: str,
    office,
    unit,
    schedule,
    role_code: str = None,
    scoped_unit=None,
    password: str = "StrongPass@2026!",
):
    emp, _ = create_employee_and_account(
        personnel_no=personnel_no,
        first_name=first_name,
        surname=surname,
        office=office,
        primary_unit=unit,
        job_title=f"{role_code or 'Staff'} Officer",
        default_schedule=schedule,
    )
    user = emp.user
    user.set_password(password)
    user.must_change_password = False
    user.save(update_fields=["password", "must_change_password"])
    if role_code:
        role = Role.objects.get(code=role_code)
        UserRole.objects.update_or_create(
            user=user,
            role=role,
            organizational_unit=scoped_unit,
            defaults={"is_active": True},
        )
    return emp, user
