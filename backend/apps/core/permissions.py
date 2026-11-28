"""
Server-side RBAC and organizational scope enforcement.
"""
from dataclasses import dataclass
from typing import Iterable, Optional

from django.db.models import Q
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission

from .models import Role, User


@dataclass
class UserScope:
    is_institutional: bool
    unit_ids: set[int]
    office_ids: set[int]
    self_employee_id: Optional[int]


def assert_password_changed(user: User):
    if getattr(user, "must_change_password", False):
        raise PermissionDenied(
            detail={
                "detail": "You must change your temporary password before accessing the system.",
                "code": "PASSWORD_CHANGE_REQUIRED",
            }
        )


def assert_has_permission(user: User, required_codes: Iterable[str]):
    assert_password_changed(user)
    if user.is_superuser:
        return
    available = user.permission_codes()
    if not any(code in available for code in required_codes):
        raise PermissionDenied("You do not have permission to perform this action.")


class ActiveChangedPasswordPermission(BasePermission):
    message = "You must change your temporary password before accessing the system."

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        if getattr(request.user, "must_change_password", False):
            raise PermissionDenied(
                detail={
                    "detail": "You must change your temporary password before accessing the system.",
                    "code": "PASSWORD_CHANGE_REQUIRED",
                }
            )
        return True


def make_permission_class(*perm_codes: str):
    class _Perm(ActiveChangedPasswordPermission):
        def has_permission(self, request, view):
            if not super().has_permission(request, view):
                return False
            if request.user.is_superuser:
                return True
            user_perms = request.user.permission_codes()
            return any(code in user_perms for code in perm_codes)

    return _Perm


def get_user_scope(user: User) -> UserScope:
    """
    Computes the exact organizational units and offices a user is authorized to inspect.
    - SYSTEM_ADMIN / HR_ADMIN / unscoped HR_OFFICER: institutional-wide access.
    - IT_ADMIN: institutional technical visibility for employee matching/department reconciliation only.
    - Scoped roles (DIRECTOR, SECTION_MANAGER, TEAM_LEAD, SHIFT_COORDINATOR, or scoped HR_OFFICER):
      assigned organizational_unit(s) and all descendant units in the hierarchy, plus units they head.
    - Pure EMPLOYEE: self_employee_id only.
    """
    from apps.organization.models import OrganizationalUnit

    self_emp = getattr(user, "employee_profile", None)
    self_emp_id = self_emp.id if self_emp else None

    if user.is_superuser:
        return UserScope(is_institutional=True, unit_ids=set(), office_ids=set(), self_employee_id=self_emp_id)

    assignments = list(user.active_role_assignments())
    role_codes = {a.role.code for a in assignments}

    if Role.SYSTEM_ADMIN in role_codes or Role.HR_ADMIN in role_codes:
        return UserScope(is_institutional=True, unit_ids=set(), office_ids=set(), self_employee_id=self_emp_id)

    for a in assignments:
        if a.role.code == Role.HR_OFFICER and a.organizational_unit_id is None and a.office_id is None:
            return UserScope(is_institutional=True, unit_ids=set(), office_ids=set(), self_employee_id=self_emp_id)

    seed_unit_ids: set[int] = set()
    office_ids: set[int] = set()
    for a in assignments:
        if a.organizational_unit_id:
            seed_unit_ids.add(a.organizational_unit_id)
        if a.office_id:
            office_ids.add(a.office_id)

    if self_emp_id:
        headed = OrganizationalUnit.objects.filter(head_employee_id=self_emp_id, is_archived=False).values_list("id", flat=True)
        seed_unit_ids.update(headed)

    expanded_units = OrganizationalUnit.get_descendant_ids_for_many(seed_unit_ids)
    return UserScope(
        is_institutional=False,
        unit_ids=expanded_units,
        office_ids=office_ids,
        self_employee_id=self_emp_id,
    )


def filter_employees_by_scope(queryset, user: User, allow_it_matching: bool = False):
    """Filter an Employee queryset according to user RBAC & organizational hierarchy scope."""
    scope = get_user_scope(user)
    if scope.is_institutional:
        return queryset
    if allow_it_matching and Role.IT_ADMIN in user.role_codes():
        return queryset

    q = Q(pk__in=[])
    if scope.self_employee_id:
        q |= Q(pk=scope.self_employee_id)
    if scope.unit_ids:
        q |= (
            Q(primary_unit_id__in=scope.unit_ids)
            | Q(directorate_id__in=scope.unit_ids)
            | Q(section_id__in=scope.unit_ids)
            | Q(subsection_id__in=scope.unit_ids)
        )
    if scope.office_ids and not scope.unit_ids:
        q |= Q(office_id__in=scope.office_ids)
    return queryset.filter(q).distinct()


def can_access_employee(user: User, employee_id: int) -> bool:
    from apps.organization.models import Employee

    return filter_employees_by_scope(Employee.objects.filter(pk=employee_id), user).exists()


def can_manage_unit(user: User, unit_id: int) -> bool:
    scope = get_user_scope(user)
    if scope.is_institutional:
        return True
    return unit_id in scope.unit_ids
