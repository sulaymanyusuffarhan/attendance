"""
TBC Institutional Organogram, Operational Subdivisions, Positions, Employees, Assignments, and ZKTeco Department Aliases.
"""
from datetime import timedelta
from typing import Iterable

from django.db import models
from django.utils import timezone


class OrganizationalUnit(models.Model):
    TYPE_CHOICES = [
        ("BOARD", "Board of Directors"),
        ("EXECUTIVE", "Executive Office"),
        ("DIRECTORATE", "Directorate"),
        ("UNIT", "Independent Unit"),
        ("SECTION", "Section"),
        ("SUBSECTION", "Operational Subsection"),
        ("TEAM", "Operational Team"),
    ]

    code = models.CharField(max_length=50, unique=True, db_index=True)
    name = models.CharField(max_length=200)
    unit_type = models.CharField(max_length=30, choices=TYPE_CHOICES, db_index=True)
    parent = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="children",
    )
    is_official_organogram = models.BooleanField(
        default=True,
        db_index=True,
        help_text="True for official TBC organogram units; False for operational subsections/teams.",
    )
    head_employee = models.ForeignKey(
        "organization.Employee",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="headed_units",
    )
    default_office = models.ForeignKey(
        "core.Office",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="organizational_units",
    )
    description = models.TextField(blank=True, default="")
    effective_from = models.DateField(null=True, blank=True)
    effective_to = models.DateField(null=True, blank=True)
    is_archived = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "organizational_units"
        ordering = ["unit_type", "name"]
        indexes = [
            models.Index(fields=["parent", "is_archived"]),
            models.Index(fields=["is_official_organogram", "unit_type"]),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.code})"

    @classmethod
    def get_descendant_ids_for_many(cls, root_ids: Iterable[int]) -> set[int]:
        """Arbitrary-depth BFS traversal without any hardcoded hierarchy depth limit."""
        roots = {int(uid) for uid in root_ids if uid}
        if not roots:
            return set()
        all_edges = list(cls.objects.values_list("id", "parent_id"))
        children_map: dict[int, list[int]] = {}
        for uid, pid in all_edges:
            if pid is not None:
                children_map.setdefault(pid, []).append(uid)
        visited = set(roots)
        queue = list(roots)
        while queue:
            current = queue.pop(0)
            for child_id in children_map.get(current, []):
                if child_id not in visited:
                    visited.add(child_id)
                    queue.append(child_id)
        return visited

    def get_descendant_ids(self) -> set[int]:
        return self.get_descendant_ids_for_many([self.id])

    def get_ancestors(self) -> list["OrganizationalUnit"]:
        chain = []
        seen = {self.id}
        curr = self.parent
        while curr is not None and curr.id not in seen:
            chain.append(curr)
            seen.add(curr.id)
            curr = curr.parent
        chain.reverse()
        return chain


class OrganizationalPosition(models.Model):
    code = models.CharField(max_length=50, unique=True, db_index=True)
    title = models.CharField(max_length=160)
    organizational_unit = models.ForeignKey(
        OrganizationalUnit,
        on_delete=models.CASCADE,
        related_name="positions",
    )
    is_leadership = models.BooleanField(default=False)
    grade = models.CharField(max_length=40, blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "organizational_positions"
        ordering = ["title"]

    def __str__(self) -> str:
        return f"{self.title} ({self.organizational_unit.code})"


class OrganizationalRelationship(models.Model):
    REL_TYPE_CHOICES = [
        ("REPORTING", "Direct Reporting Hierarchy"),
        ("OPERATIONAL_SUBDIVISION", "Operational Subdivision Under Official Unit"),
        ("MATRIX_OVERSIGHT", "Cross-Unit Matrix / Technical Oversight"),
    ]

    parent_unit = models.ForeignKey(
        OrganizationalUnit,
        on_delete=models.CASCADE,
        related_name="outgoing_relationships",
    )
    child_unit = models.ForeignKey(
        OrganizationalUnit,
        on_delete=models.CASCADE,
        related_name="incoming_relationships",
    )
    relationship_type = models.CharField(max_length=40, choices=REL_TYPE_CHOICES, default="REPORTING")
    effective_from = models.DateField(default=timezone.localdate)
    effective_to = models.DateField(null=True, blank=True)
    notes = models.CharField(max_length=255, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "organizational_relationships"
        indexes = [
            models.Index(fields=["parent_unit", "child_unit"]),
        ]


class Employee(models.Model):
    STATUS_CHOICES = [
        ("ACTIVE", "Active"),
        ("ON_LEAVE", "On Long-Term Leave"),
        ("SECONDED", "Seconded / External Attachment"),
        ("SUSPENDED", "Suspended"),
        ("INACTIVE", "Exited / Retired"),
    ]

    personnel_no = models.CharField(
        max_length=40,
        unique=True,
        db_index=True,
        help_text="ZKTeco Personnel Number — primary deterministic matching identifier.",
    )
    user = models.OneToOneField(
        "core.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="employee_profile",
    )
    first_name = models.CharField(max_length=80)
    middle_name = models.CharField(max_length=80, blank=True, default="")
    surname = models.CharField(max_length=80)
    full_name = models.CharField(max_length=240, db_index=True)
    official_email = models.EmailField(blank=True, default="")
    phone_number = models.CharField(max_length=40, blank=True, default="")

    office = models.ForeignKey(
        "core.Office",
        on_delete=models.PROTECT,
        related_name="employees",
    )
    primary_unit = models.ForeignKey(
        OrganizationalUnit,
        on_delete=models.PROTECT,
        related_name="primary_employees",
    )
    directorate = models.ForeignKey(
        OrganizationalUnit,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="directorate_employees",
    )
    section = models.ForeignKey(
        OrganizationalUnit,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="section_employees",
    )
    subsection = models.ForeignKey(
        OrganizationalUnit,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="subsection_employees",
    )
    job_title = models.CharField(max_length=160)
    position = models.ForeignKey(
        OrganizationalPosition,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="incumbents",
    )
    reporting_manager = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="direct_reports",
    )
    employment_status = models.CharField(max_length=30, choices=STATUS_CHOICES, default="ACTIVE", db_index=True)
    default_schedule = models.ForeignKey(
        "schedules.WorkSchedule",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="default_employees",
    )
    assignment_effective_date = models.DateField(default=timezone.localdate)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "employees"
        ordering = ["personnel_no"]
        indexes = [
            models.Index(fields=["office", "employment_status"]),
            models.Index(fields=["primary_unit", "employment_status"]),
            models.Index(fields=["directorate", "section"]),
        ]

    def save(self, *args, **kwargs):
        parts = [self.first_name.strip(), self.middle_name.strip(), self.surname.strip()]
        self.full_name = " ".join(p for p in parts if p)
        self.personnel_no = str(self.personnel_no).strip()
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.full_name} ({self.personnel_no})"


class EmployeeAssignment(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="assignment_history")
    office = models.ForeignKey("core.Office", on_delete=models.PROTECT, related_name="assignment_records")
    organizational_unit = models.ForeignKey(
        OrganizationalUnit,
        on_delete=models.PROTECT,
        related_name="employee_assignment_records",
    )
    position = models.ForeignKey(
        OrganizationalPosition,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assignment_records",
    )
    job_title = models.CharField(max_length=160, blank=True, default="")
    reporting_manager = models.ForeignKey(
        Employee,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="supervised_assignment_records",
    )
    effective_from = models.DateField(db_index=True)
    effective_to = models.DateField(null=True, blank=True, db_index=True)
    is_primary = models.BooleanField(default=True)
    change_reason = models.CharField(max_length=255, blank=True, default="Initial assignment")
    recorded_by = models.ForeignKey(
        "core.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="recorded_employee_assignments",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "employee_assignments"
        ordering = ["-effective_from", "-id"]
        indexes = [
            models.Index(fields=["employee", "effective_from", "effective_to"]),
        ]

    @classmethod
    def record_transfer(
        cls,
        *,
        employee: Employee,
        office,
        unit: OrganizationalUnit,
        job_title: str,
        position=None,
        reporting_manager=None,
        effective_from=None,
        change_reason: str = "Organizational transfer",
        actor=None,
    ):
        eff = effective_from or timezone.localdate()
        active_records = cls.objects.filter(employee=employee, effective_to__isnull=True)
        for rec in active_records:
            end_dt = eff - timedelta(days=1) if eff > rec.effective_from else eff
            rec.effective_to = end_dt
            rec.is_primary = False
            rec.save(update_fields=["effective_to", "is_primary"])

        return cls.objects.create(
            employee=employee,
            office=office,
            organizational_unit=unit,
            position=position,
            job_title=job_title,
            reporting_manager=reporting_manager,
            effective_from=eff,
            is_primary=True,
            change_reason=change_reason,
            recorded_by=actor,
        )


class DepartmentAlias(models.Model):
    STATUS_CHOICES = [
        ("PROPOSED", "Proposed (Awaiting HR Confirmation)"),
        ("CONFIRMED", "Confirmed Official Mapping"),
        ("UNMAPPED", "Unmapped Source Label"),
        ("REJECTED", "Rejected"),
    ]

    source_label = models.CharField(
        max_length=150,
        unique=True,
        db_index=True,
        help_text="Exact uppercase-normalized ZKTeco Department label (e.g., 'NEWS & C. AFFAIRS').",
    )
    organizational_unit = models.ForeignKey(
        OrganizationalUnit,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="zkteco_aliases",
    )
    default_office = models.ForeignKey(
        "core.Office",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="department_aliases",
    )
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default="PROPOSED", db_index=True)
    notes = models.TextField(blank=True, default="")
    mapping_history = models.JSONField(default=list, blank=True)
    confirmed_by = models.ForeignKey(
        "core.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="confirmed_department_aliases",
    )
    confirmed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "department_aliases"
        ordering = ["source_label"]

    def save(self, *args, **kwargs):
        self.source_label = " ".join((self.source_label or "").strip().upper().split())
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        target = self.organizational_unit.name if self.organizational_unit_id else "UNMAPPED"
        return f"{self.source_label} -> {target} [{self.status}]"
