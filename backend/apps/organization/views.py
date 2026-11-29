"""
Organizational Structure, Operational Subdivisions, Employee Management, Excel Import, and Department Alias API views.
"""
import csv
import re
from datetime import datetime
from io import BytesIO, StringIO

import openpyxl
from django.db.models import Count, Q
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from apps.core.models import Office
from apps.core.permissions import (
    ActiveChangedPasswordPermission,
    assert_has_permission,
    can_manage_unit,
    filter_employees_by_scope,
    get_user_scope,
)
from apps.core.services import record_audit

from .models import (
    DepartmentAlias,
    Employee,
    EmployeeAssignment,
    OrganizationalPosition,
    OrganizationalRelationship,
    OrganizationalUnit,
)
from .serializers import (
    DepartmentAliasSerializer,
    EmployeeAssignmentSerializer,
    EmployeeSerializer,
    OrganizationalPositionSerializer,
    OrganizationalRelationshipSerializer,
    OrganizationalUnitSerializer,
)
from .services import (
    create_employee_and_account,
    generate_employee_import_template_bytes,
    resolve_unit_lineage,
    sync_unit_leader_role,
    transfer_employee,
)


class OrganizationalUnitViewSet(viewsets.ModelViewSet):
    serializer_class = OrganizationalUnitSerializer
    permission_classes = [ActiveChangedPasswordPermission]
    filterset_fields = ["unit_type", "is_official_organogram", "is_archived", "parent", "default_office"]
    search_fields = ["code", "name", "description"]

    def get_queryset(self):
        return (
            OrganizationalUnit.objects.select_related("parent", "head_employee", "default_office")
            .annotate(direct_employee_count=Count("primary_employees", distinct=True))
            .order_by("unit_type", "name")
        )

    def perform_create(self, serializer):
        is_official = serializer.validated_data.get("is_official_organogram", False)
        unit_type = serializer.validated_data.get("unit_type")
        parent = serializer.validated_data.get("parent")

        if is_official or unit_type in {"BOARD", "EXECUTIVE", "DIRECTORATE", "UNIT", "SECTION"}:
            assert_has_permission(self.request.user, ["org.manage_official_structure"])
        else:
            assert_has_permission(
                self.request.user,
                ["org.manage_operational_subdivisions", "org.manage_official_structure"],
            )
            if parent and not can_manage_unit(self.request.user, parent.id):
                raise PermissionDenied("You can only create operational subdivisions beneath units in your scope.")

        unit = serializer.save()
        sync_unit_leader_role(unit, actor=self.request.user)
        if unit.parent_id:
            OrganizationalRelationship.objects.get_or_create(
                parent_unit_id=unit.parent_id,
                child_unit=unit,
                relationship_type="REPORTING" if unit.is_official_organogram else "OPERATIONAL_SUBDIVISION",
                defaults={"effective_from": unit.effective_from or timezone.localdate()},
            )
        record_audit(
            actor=self.request.user,
            action="ORG_UNIT_CREATED",
            module="ORGANIZATION",
            target_type="OrganizationalUnit",
            target_id=unit.id,
            request=self.request,
            after_state={
                "code": unit.code,
                "name": unit.name,
                "unit_type": unit.unit_type,
                "is_official_organogram": unit.is_official_organogram,
            },
        )

    def perform_update(self, serializer):
        unit: OrganizationalUnit = serializer.instance
        if unit.is_official_organogram:
            assert_has_permission(self.request.user, ["org.manage_official_structure"])
        else:
            assert_has_permission(
                self.request.user,
                ["org.manage_operational_subdivisions", "org.manage_official_structure"],
            )
            if not can_manage_unit(self.request.user, unit.id):
                raise PermissionDenied("Unit is outside your authorized scope.")

        prev_head = unit.head_employee_id
        updated = serializer.save()
        sync_unit_leader_role(updated, previous_head_id=prev_head, actor=self.request.user)
        record_audit(
            actor=self.request.user,
            action="ORG_UNIT_UPDATED",
            module="ORGANIZATION",
            target_type="OrganizationalUnit",
            target_id=updated.id,
            request=self.request,
            before_state={"head_employee": prev_head},
            after_state={"head_employee": updated.head_employee_id, "is_archived": updated.is_archived},
        )

    @action(detail=True, methods=["post"], url_path="archive")
    def archive_unit(self, request, pk=None):
        unit: OrganizationalUnit = self.get_object()
        if unit.is_official_organogram:
            assert_has_permission(request.user, ["org.manage_official_structure"])
        else:
            assert_has_permission(request.user, ["org.manage_operational_subdivisions", "org.manage_official_structure"])
            if not can_manage_unit(request.user, unit.id):
                raise PermissionDenied("Unit is outside your authorized scope.")
        unit.is_archived = True
        unit.effective_to = timezone.localdate()
        unit.save(update_fields=["is_archived", "effective_to", "updated_at"])
        record_audit(
            actor=request.user,
            action="ORG_UNIT_ARCHIVED",
            module="ORGANIZATION",
            target_type="OrganizationalUnit",
            target_id=unit.id,
            request=request,
        )
        return Response(OrganizationalUnitSerializer(unit).data)

    @action(detail=False, methods=["get"], url_path="tree")
    def tree(self, request):
        include_archived = request.query_params.get("include_archived", "false").lower() == "true"
        qs = OrganizationalUnit.objects.select_related("head_employee", "default_office")
        if not include_archived:
            qs = qs.filter(is_archived=False)
        units = list(qs)

        # Count distinct active employees aggregated per subtree without double-counting
        emp_rows = list(
            Employee.objects.filter(employment_status="ACTIVE").values_list(
                "id", "primary_unit_id", "directorate_id", "section_id", "subsection_id"
            )
        )
        direct_sets: dict[int, set[int]] = {u.id: set() for u in units}
        for emp_id, p_uid, d_uid, s_uid, sub_uid in emp_rows:
            for uid in (p_uid, d_uid, s_uid, sub_uid):
                if uid in direct_sets:
                    direct_sets[uid].add(emp_id)

        children_map: dict[int | None, list[OrganizationalUnit]] = {}
        for u in units:
            children_map.setdefault(u.parent_id, []).append(u)

        def build_node(u: OrganizationalUnit) -> tuple[dict, set[int]]:
            agg_emps = set(direct_sets.get(u.id, set()))
            child_nodes = []
            for ch in sorted(children_map.get(u.id, []), key=lambda x: (not x.is_official_organogram, x.name)):
                ch_dict, ch_emps = build_node(ch)
                child_nodes.append(ch_dict)
                agg_emps.update(ch_emps)
            node = {
                "id": u.id,
                "code": u.code,
                "name": u.name,
                "unit_type": u.unit_type,
                "parent": u.parent_id,
                "is_official_organogram": u.is_official_organogram,
                "is_archived": u.is_archived,
                "head_employee": u.head_employee_id,
                "head_employee_name": u.head_employee.full_name if u.head_employee_id else None,
                "default_office_name": u.default_office.name if u.default_office_id else None,
                "direct_employee_count": len(direct_sets.get(u.id, set())),
                "aggregated_employee_count": len(agg_emps),
                "children": child_nodes,
            }
            return node, agg_emps

        roots = [build_node(r)[0] for r in children_map.get(None, [])]
        return Response(roots)


class OrganizationalPositionViewSet(viewsets.ModelViewSet):
    queryset = OrganizationalPosition.objects.select_related("organizational_unit").all()
    serializer_class = OrganizationalPositionSerializer
    permission_classes = [ActiveChangedPasswordPermission]
    filterset_fields = ["organizational_unit", "is_leadership", "is_active"]

    def perform_create(self, serializer):
        assert_has_permission(self.request.user, ["org.manage_official_structure", "hr.manage_employees"])
        serializer.save()


class EmployeeViewSet(viewsets.ModelViewSet):
    serializer_class = EmployeeSerializer
    permission_classes = [ActiveChangedPasswordPermission]
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    filterset_fields = [
        "office",
        "primary_unit",
        "directorate",
        "section",
        "subsection",
        "employment_status",
        "default_schedule",
    ]
    search_fields = ["personnel_no", "full_name", "first_name", "surname", "job_title", "official_email"]

    def get_queryset(self):
        base_qs = Employee.objects.select_related(
            "user",
            "office",
            "primary_unit",
            "directorate",
            "section",
            "subsection",
            "reporting_manager",
            "default_schedule",
        )
        unit_filter = self.request.query_params.get("unit_subtree")
        if unit_filter and unit_filter.isdigit():
            desc_ids = OrganizationalUnit.get_descendant_ids_for_many([int(unit_filter)])
            base_qs = base_qs.filter(
                Q(primary_unit_id__in=desc_ids)
                | Q(directorate_id__in=desc_ids)
                | Q(section_id__in=desc_ids)
                | Q(subsection_id__in=desc_ids)
            ).distinct()
        return filter_employees_by_scope(base_qs, self.request.user, allow_it_matching=True)

    def create(self, request, *args, **kwargs):
        assert_has_permission(request.user, ["hr.manage_employees"])
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        vd = serializer.validated_data

        employee, temp_password = create_employee_and_account(
            personnel_no=vd["personnel_no"],
            first_name=vd["first_name"],
            middle_name=vd.get("middle_name", ""),
            surname=vd["surname"],
            official_email=vd.get("official_email", ""),
            phone_number=vd.get("phone_number", ""),
            office=vd["office"],
            primary_unit=vd["primary_unit"],
            job_title=vd["job_title"],
            position=vd.get("position"),
            reporting_manager=vd.get("reporting_manager"),
            employment_status=vd.get("employment_status", "ACTIVE"),
            default_schedule=vd.get("default_schedule"),
            assignment_effective_date=vd.get("assignment_effective_date"),
            actor=request.user,
        )
        record_audit(
            actor=request.user,
            action="EMPLOYEE_CREATED",
            module="EMPLOYEES",
            target_type="Employee",
            target_id=employee.id,
            request=request,
            after_state={
                "personnel_no": employee.personnel_no,
                "username": employee.user.username if employee.user else None,
                "office": employee.office.code,
                "unit": employee.primary_unit.code,
            },
        )
        out = EmployeeSerializer(employee).data
        out["provisioned_account"] = {
            "username": employee.user.username,
            "temporary_password": temp_password,
            "must_change_password": True,
        }
        return Response(out, status=status.HTTP_201_CREATED)

    def perform_update(self, serializer):
        assert_has_permission(self.request.user, ["hr.manage_employees"])
        inst: Employee = serializer.instance
        new_unit = serializer.validated_data.get("primary_unit", inst.primary_unit)
        new_office = serializer.validated_data.get("office", inst.office)
        new_sched = serializer.validated_data.get("default_schedule", inst.default_schedule)
        unit_changed = new_unit.id != inst.primary_unit_id or new_office.id != inst.office_id
        sched_changed = (new_sched.id if new_sched else None) != inst.default_schedule_id

        directorate, section, subsection = resolve_unit_lineage(new_unit)
        updated = serializer.save(directorate=directorate, section=section, subsection=subsection)

        if unit_changed:
            EmployeeAssignment.record_transfer(
                employee=updated,
                office=updated.office,
                unit=updated.primary_unit,
                job_title=updated.job_title,
                position=updated.position,
                reporting_manager=updated.reporting_manager,
                effective_from=updated.assignment_effective_date or timezone.localdate(),
                change_reason="Employee profile assignment updated",
                actor=self.request.user,
            )
        if sched_changed and new_sched is not None:
            from apps.schedules.models import ScheduleAssignment

            ScheduleAssignment.assign_schedule(
                employee=updated,
                schedule=new_sched,
                effective_from=timezone.localdate(),
                actor=self.request.user,
                reason="Default schedule updated",
            )
        record_audit(
            actor=self.request.user,
            action="EMPLOYEE_UPDATED",
            module="EMPLOYEES",
            target_type="Employee",
            target_id=updated.id,
            request=self.request,
        )

    @action(detail=True, methods=["post"], url_path="transfer")
    def transfer(self, request, pk=None):
        employee: Employee = self.get_object()
        # Allow HR_ADMIN to transfer across departments/offices, or scoped manager to move between teams in their scope
        new_unit_id = request.data.get("primary_unit") or employee.primary_unit_id
        new_office_id = request.data.get("office") or employee.office_id
        new_unit = OrganizationalUnit.objects.filter(pk=new_unit_id).first()
        new_office = Office.objects.filter(pk=new_office_id).first()
        if not new_unit or not new_office:
            return Response({"detail": "Valid target organizational unit and office are required."}, status=400)

        user_perms = request.user.permission_codes()
        if "hr.manage_employees" not in user_perms and not request.user.is_superuser:
            if "org.manage_operational_subdivisions" in user_perms:
                if not (can_manage_unit(request.user, employee.primary_unit_id) and can_manage_unit(request.user, new_unit.id)):
                    raise PermissionDenied("You may only move employees between teams within your authorized scope.")
                if new_office.id != employee.office_id:
                    raise PermissionDenied("Office transfers require HR Administrator authorization.")
            else:
                raise PermissionDenied("Insufficient permission to transfer employees.")

        eff_str = request.data.get("effective_from")
        eff_date = datetime.strptime(eff_str, "%Y-%m-%d").date() if eff_str else timezone.localdate()
        reason = request.data.get("change_reason") or "Department/Team transfer"
        new_manager_id = request.data.get("reporting_manager")
        new_manager = Employee.objects.filter(pk=new_manager_id).first() if new_manager_id else None

        updated = transfer_employee(
            employee=employee,
            new_office=new_office,
            new_unit=new_unit,
            new_job_title=request.data.get("job_title") or employee.job_title,
            new_manager=new_manager,
            effective_from=eff_date,
            change_reason=reason,
            actor=request.user,
        )
        record_audit(
            actor=request.user,
            action="EMPLOYEE_TRANSFERRED",
            module="EMPLOYEES",
            target_type="Employee",
            target_id=updated.id,
            request=request,
            after_state={
                "office": new_office.code,
                "unit": new_unit.code,
                "effective_from": str(eff_date),
                "reason": reason,
            },
        )
        return Response(EmployeeSerializer(updated).data)

    @action(detail=True, methods=["get"], url_path="assignment-history")
    def assignment_history(self, request, pk=None):
        employee: Employee = self.get_object()
        records = employee.assignment_history.select_related("office", "organizational_unit", "reporting_manager").all()
        return Response(EmployeeAssignmentSerializer(records, many=True).data)

    @action(detail=False, methods=["get"], url_path="import-template")
    def import_template(self, request):
        assert_has_permission(request.user, ["hr.manage_employees"])
        content = generate_employee_import_template_bytes()
        resp = HttpResponse(
            content,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        resp["Content-Disposition"] = 'attachment; filename="tbc_employee_import_template.xlsx"'
        return resp

    @action(detail=False, methods=["post"], url_path="import-excel")
    def import_excel(self, request):
        assert_has_permission(request.user, ["hr.manage_employees", "system.configure"])
        upload = request.FILES.get("file")
        if not upload:
            return Response({"detail": "Employee Excel (.xlsx) or CSV (.csv) file is required."}, status=400)
        fname = upload.name.lower()
        if not (fname.endswith(".xlsx") or fname.endswith(".csv")):
            return Response({"detail": "Only .xlsx Excel workbooks or .csv files are accepted."}, status=400)

        raw_bytes = upload.read()
        if fname.endswith(".csv"):
            try:
                decoded = raw_bytes.decode("utf-8-sig", errors="replace")
                rows = [tuple(r) for r in csv.reader(StringIO(decoded))]
            except Exception:
                return Response({"detail": "Invalid or unreadable CSV file."}, status=400)
        else:
            try:
                wb = openpyxl.load_workbook(BytesIO(raw_bytes), data_only=True)
                ws = wb.active
                rows = list(ws.iter_rows(values_only=True))
            except Exception:
                return Response({"detail": "Invalid or corrupted Excel workbook."}, status=400)

        from apps.schedules.models import WorkSchedule
        from .services import resolve_unit_lineage

        if len(rows) < 2:
            return Response({"detail": "Imported list contains no employee rows."}, status=400)

        # Support header-based column mapping when recognizable headers exist, falling back to positional columns
        hdr_norm = [re.sub(r"[^a-z0-9]", "", str(c or "").lower()) for c in rows[0]]
        col_idx: dict[str, int] = {}
        for i, h in enumerate(hdr_norm):
            if h in {"personnelno", "personnelid", "empno", "empid", "employeeid", "employeeno", "id", "pin"}:
                col_idx.setdefault("personnel_no", i)
            elif h in {"firstname", "givenname"}:
                col_idx.setdefault("first_name", i)
            elif h in {"middlename"}:
                col_idx.setdefault("middle_name", i)
            elif h in {"surname", "lastname", "familyname"}:
                col_idx.setdefault("surname", i)
            elif h in {"fullname", "name", "employeename"}:
                col_idx.setdefault("full_name", i)
            elif "email" in h:
                col_idx.setdefault("email", i)
            elif "phone" in h or "mobile" in h:
                col_idx.setdefault("phone", i)
            elif "office" in h or "station" in h or "location" in h:
                col_idx.setdefault("office", i)
            elif "unit" in h or "dept" in h or "department" in h or "section" in h or "team" in h:
                col_idx.setdefault("unit", i)
            elif "title" in h or "designation" in h or "position" in h or "role" in h:
                col_idx.setdefault("job_title", i)
            elif "sched" in h or "shift" in h:
                col_idx.setdefault("schedule", i)
            elif "effective" in h or "startdate" in h or "hiredate" in h:
                col_idx.setdefault("effective", i)

        use_positional = "personnel_no" not in col_idx

        def _cell(r_tuple, key: str, pos_fallback: int, default: str = "") -> str:
            idx_c = pos_fallback if use_positional else col_idx.get(key, -1)
            if idx_c < 0 or idx_c >= len(r_tuple) or r_tuple[idx_c] is None:
                return default
            return str(r_tuple[idx_c]).strip()

        default_office = (
            Office.objects.filter(code__icontains="MIKOCHENI").first()
            or Office.objects.filter(is_active=True).order_by("id").first()
        )
        hq_root = (
            OrganizationalUnit.objects.filter(parent__isnull=True).first()
            or OrganizationalUnit.objects.order_by("id").first()
        )

        created_accounts = []
        updated_employees = []
        errors = []

        for idx, row in enumerate(rows[1:], start=2):
            if not row or all(c is None or not str(c).strip() for c in row):
                continue
            personnel_no = _cell(row, "personnel_no", 0)
            if not personnel_no:
                continue

            first_name = _cell(row, "first_name", 1)
            middle_name = _cell(row, "middle_name", 2)
            surname = _cell(row, "surname", 3)
            full_name_cell = _cell(row, "full_name", -1)
            if not first_name and full_name_cell:
                parts = full_name_cell.split()
                first_name = parts[0] if parts else "Staff"
                surname = parts[-1] if len(parts) > 1 else f"PNO-{personnel_no}"
                middle_name = " ".join(parts[1:-1]) if len(parts) > 2 else ""
            if not first_name:
                first_name = "Staff"
            if not surname:
                surname = f"PNO-{personnel_no}"

            email = _cell(row, "email", 4)
            phone = _cell(row, "phone", 5)
            office_raw = _cell(row, "office", 6)
            unit_raw = _cell(row, "unit", 7)
            job_title = _cell(row, "job_title", 8, "Officer") or "Officer"
            sched_code = _cell(row, "schedule", 9, "SCHED_D").upper() or "SCHED_D"
            eff_idx = 10 if use_positional else col_idx.get("effective", -1)
            eff_raw = row[eff_idx] if (0 <= eff_idx < len(row)) else None

            office = None
            if office_raw:
                office = (
                    Office.objects.filter(code__iexact=office_raw).first()
                    or Office.objects.filter(name__icontains=office_raw).first()
                )
            if office is None:
                office = default_office

            unit = None
            if unit_raw:
                unit = (
                    OrganizationalUnit.objects.filter(code__iexact=unit_raw).first()
                    or OrganizationalUnit.objects.filter(name__iexact=unit_raw).first()
                )
                if unit is None:
                    alias_match = DepartmentAlias.objects.filter(
                        source_label__iexact=unit_raw, organizational_unit__isnull=False
                    ).select_related("organizational_unit").first()
                    if alias_match:
                        unit = alias_match.organizational_unit
                if unit is None:
                    # Auto-create operational unit under TBC HQ so new departments in imported rosters never fail
                    slug = re.sub(r"[^A-Z0-9]+", "-", unit_raw.upper()).strip("-")[:20] or "DEPT"
                    cand_code = f"UNIT-{slug}"
                    suffix = 2
                    while OrganizationalUnit.objects.filter(code=cand_code).exists():
                        cand_code = f"UNIT-{slug[:17]}-{suffix}"
                        suffix += 1
                    unit = OrganizationalUnit.objects.create(
                        code=cand_code,
                        name=unit_raw,
                        unit_type="SECTION",
                        parent=hq_root,
                        is_official_organogram=False,
                        is_archived=False,
                    )
                    DepartmentAlias.objects.update_or_create(
                        source_label=unit_raw.upper(),
                        defaults={"organizational_unit": unit, "status": "CONFIRMED", "confirmed_by": request.user},
                    )
            if unit is None:
                unit = hq_root

            if not office or not unit:
                errors.append(
                    {
                        "row": idx,
                        "personnel_no": personnel_no,
                        "error": f"Could not resolve Office '{office_raw}' or Unit '{unit_raw}'.",
                    }
                )
                continue

            schedule = (
                WorkSchedule.objects.filter(code__iexact=sched_code).first()
                or WorkSchedule.objects.filter(code="SCHED_D").first()
            )
            eff_date = timezone.localdate()
            if eff_raw:
                try:
                    eff_date = (
                        eff_raw.date()
                        if hasattr(eff_raw, "date")
                        else datetime.strptime(str(eff_raw)[:10], "%Y-%m-%d").date()
                    )
                except Exception:
                    pass

            existing_emp = Employee.objects.filter(personnel_no=personnel_no).select_related("user").first()
            if existing_emp:
                directorate, section, subsection = resolve_unit_lineage(unit)
                existing_emp.first_name = first_name
                existing_emp.middle_name = middle_name
                existing_emp.surname = surname
                existing_emp.full_name = " ".join(p for p in [first_name, middle_name, surname] if p)
                if email:
                    existing_emp.official_email = email
                if phone:
                    existing_emp.phone_number = phone
                existing_emp.office = office
                existing_emp.primary_unit = unit
                existing_emp.directorate = directorate
                existing_emp.section = section
                existing_emp.subsection = subsection
                existing_emp.job_title = job_title
                if schedule:
                    existing_emp.default_schedule = schedule
                existing_emp.save()
                if existing_emp.user:
                    existing_emp.user.full_name = existing_emp.full_name
                    if email:
                        existing_emp.user.email = email
                    existing_emp.user.save(update_fields=["full_name", "email"])
                updated_employees.append(
                    {"personnel_no": existing_emp.personnel_no, "full_name": existing_emp.full_name}
                )
                continue

            emp, temp_pwd = create_employee_and_account(
                personnel_no=personnel_no,
                first_name=first_name,
                middle_name=middle_name,
                surname=surname,
                official_email=email,
                phone_number=phone,
                office=office,
                primary_unit=unit,
                job_title=job_title,
                default_schedule=schedule,
                assignment_effective_date=eff_date,
                actor=request.user,
            )
            created_accounts.append(
                {
                    "personnel_no": emp.personnel_no,
                    "full_name": emp.full_name,
                    "username": emp.user.username,
                    "temporary_password": temp_pwd,
                }
            )

        record_audit(
            actor=request.user,
            action="EMPLOYEES_IMPORTED_EXCEL",
            module="EMPLOYEES",
            request=request,
            after_state={
                "imported_count": len(created_accounts),
                "updated_count": len(updated_employees),
                "error_count": len(errors),
            },
        )
        return Response(
            {
                "imported_count": len(created_accounts),
                "updated_count": len(updated_employees),
                "provisioned_accounts": created_accounts,
                "updated_employees": updated_employees,
                "errors": errors,
            },
            status=status.HTTP_201_CREATED if (created_accounts or updated_employees) else status.HTTP_200_OK,
        )


def _apply_alias_backfill(alias: DepartmentAlias) -> None:
    """
    When a ZKTeco DepartmentAlias is linked to an OrganizationalUnit, immediately update
    extracted biometric rows, reassign any auto-imported staff still in UNIT-ZK-IMPORTED
    from that ZKTeco department, update their daily summaries, and resolve UNKNOWN_DEPARTMENT anomalies.
    """
    if not alias.organizational_unit_id or alias.status not in {"CONFIRMED", "PROPOSED"}:
        return

    from apps.biometrics.models import ExtractedAttendanceRecord
    from apps.operations.models import AttendanceAnomaly, AttendanceDailySummary
    from .services import resolve_unit_lineage

    target_unit = alias.organizational_unit
    src_label = alias.source_label.strip().upper()

    ExtractedAttendanceRecord.objects.filter(source_department__iexact=src_label).update(
        resolved_unit=target_unit
    )

    emp_ids = list(
        ExtractedAttendanceRecord.objects.filter(
            source_department__iexact=src_label,
            matched_employee__isnull=False,
            matched_employee__primary_unit__code="UNIT-ZK-IMPORTED",
        )
        .values_list("matched_employee_id", flat=True)
        .distinct()
    )
    if emp_ids:
        directorate, section, subsection = resolve_unit_lineage(target_unit)
        Employee.objects.filter(id__in=emp_ids).update(
            primary_unit=target_unit,
            directorate=directorate,
            section=section,
            subsection=subsection,
        )
        EmployeeAssignment.objects.filter(
            employee_id__in=emp_ids,
            organizational_unit__code="UNIT-ZK-IMPORTED",
        ).update(organizational_unit=target_unit)
        AttendanceDailySummary.objects.filter(
            employee_id__in=emp_ids,
            organizational_unit__code="UNIT-ZK-IMPORTED",
        ).update(organizational_unit=target_unit)

    if alias.status == "CONFIRMED":
        AttendanceAnomaly.objects.filter(
            anomaly_type="UNKNOWN_DEPARTMENT",
            description__icontains=f"'{src_label}'",
        ).exclude(status="RESOLVED").update(
            status="RESOLVED",
            hr_resolution_notes=f"Mapped ZKTeco department '{src_label}' to {target_unit.name}.",
            resolved_at=timezone.now(),
        )


class DepartmentAliasViewSet(viewsets.ModelViewSet):
    queryset = DepartmentAlias.objects.select_related("organizational_unit", "default_office", "confirmed_by").all()
    serializer_class = DepartmentAliasSerializer
    permission_classes = [ActiveChangedPasswordPermission]
    filterset_fields = ["status", "organizational_unit"]
    search_fields = ["source_label", "notes"]

    def perform_create(self, serializer):
        assert_has_permission(
            self.request.user,
            ["org.manage_official_structure", "hr.manage_employees", "biometrics.manage_imports"],
        )
        alias = serializer.save(
            mapping_history=[
                {
                    "timestamp": timezone.now().isoformat(),
                    "actor": self.request.user.username,
                    "action": "CREATED",
                    "status": serializer.validated_data.get("status", "PROPOSED"),
                    "unit_id": serializer.validated_data.get("organizational_unit").id
                    if serializer.validated_data.get("organizational_unit")
                    else None,
                }
            ]
        )
        _apply_alias_backfill(alias)
        record_audit(
            actor=self.request.user,
            action="DEPARTMENT_ALIAS_CREATED",
            module="ORGANIZATION",
            target_type="DepartmentAlias",
            target_id=alias.id,
            request=self.request,
            after_state={"source_label": alias.source_label, "status": alias.status},
        )

    def perform_update(self, serializer):
        assert_has_permission(
            self.request.user,
            ["org.manage_official_structure", "hr.manage_employees", "biometrics.manage_imports"],
        )
        inst: DepartmentAlias = serializer.instance
        new_status = serializer.validated_data.get("status", inst.status)
        if new_status == "CONFIRMED":
            # HR/System Admins confirm official organizational mappings
            assert_has_permission(
                self.request.user,
                ["org.manage_official_structure", "hr.manage_employees", "system.configure"],
            )
        history = list(inst.mapping_history or [])
        target_unit = serializer.validated_data.get("organizational_unit", inst.organizational_unit)
        history.append(
            {
                "timestamp": timezone.now().isoformat(),
                "actor": self.request.user.username,
                "action": "UPDATED",
                "previous_unit_id": inst.organizational_unit_id,
                "new_unit_id": target_unit.id if target_unit else None,
                "status": new_status,
            }
        )
        extra = {"mapping_history": history}
        if new_status == "CONFIRMED":
            extra["confirmed_by"] = self.request.user
            extra["confirmed_at"] = timezone.now()
        alias = serializer.save(**extra)
        _apply_alias_backfill(alias)
        record_audit(
            actor=self.request.user,
            action="DEPARTMENT_ALIAS_UPDATED",
            module="ORGANIZATION",
            target_type="DepartmentAlias",
            target_id=alias.id,
            request=self.request,
            after_state={"source_label": alias.source_label, "status": alias.status, "unit": alias.organizational_unit_id},
        )
