"""
Organizational Structure, Operational Subdivisions, Employee Management, Excel Import, and Department Alias API views.
"""
from datetime import datetime
from io import BytesIO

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
        assert_has_permission(request.user, ["hr.manage_employees"])
        upload = request.FILES.get("file")
        if not upload:
            return Response({"detail": "Excel file (.xlsx) is required."}, status=400)
        if not upload.name.lower().endswith(".xlsx"):
            return Response({"detail": "Only approved .xlsx Excel templates are accepted."}, status=400)

        try:
            wb = openpyxl.load_workbook(BytesIO(upload.read()), data_only=True)
            ws = wb.active
        except Exception:
            return Response({"detail": "Invalid or corrupted Excel workbook."}, status=400)

        from apps.schedules.models import WorkSchedule

        rows = list(ws.iter_rows(values_only=True))
        if len(rows) < 2:
            return Response({"detail": "Workbook contains no employee rows."}, status=400)

        created_accounts = []
        errors = []
        for idx, row in enumerate(rows[1:], start=2):
            if not row or not row[0]:
                continue
            personnel_no = str(row[0]).strip()
            first_name = str(row[1] or "").strip()
            middle_name = str(row[2] or "").strip()
            surname = str(row[3] or "").strip()
            email = str(row[4] or "").strip()
            phone = str(row[5] or "").strip()
            office_code = str(row[6] or "").strip().upper()
            unit_code = str(row[7] or "").strip().upper()
            job_title = str(row[8] or "Officer").strip()
            sched_code = str(row[9] or "SCHED_D").strip().upper()
            eff_raw = row[10]

            if Employee.objects.filter(personnel_no=personnel_no).exists():
                errors.append({"row": idx, "personnel_no": personnel_no, "error": "Personnel number already exists."})
                continue
            office = Office.objects.filter(code=office_code).first()
            unit = OrganizationalUnit.objects.filter(code=unit_code).first()
            if not office or not unit:
                errors.append(
                    {
                        "row": idx,
                        "personnel_no": personnel_no,
                        "error": f"Unknown Office_Code '{office_code}' or Unit_Code '{unit_code}'.",
                    }
                )
                continue
            schedule = WorkSchedule.objects.filter(code=sched_code).first()
            eff_date = timezone.localdate()
            if eff_raw:
                try:
                    eff_date = eff_raw.date() if hasattr(eff_raw, "date") else datetime.strptime(str(eff_raw)[:10], "%Y-%m-%d").date()
                except Exception:
                    pass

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
            after_state={"imported_count": len(created_accounts), "error_count": len(errors)},
        )
        return Response(
            {
                "imported_count": len(created_accounts),
                "provisioned_accounts": created_accounts,
                "errors": errors,
            },
            status=status.HTTP_201_CREATED if created_accounts else status.HTTP_200_OK,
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
            # Only HR/System Admins confirm official organizational mappings
            assert_has_permission(self.request.user, ["org.manage_official_structure", "hr.manage_employees"])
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
        record_audit(
            actor=self.request.user,
            action="DEPARTMENT_ALIAS_UPDATED",
            module="ORGANIZATION",
            target_type="DepartmentAlias",
            target_id=alias.id,
            request=self.request,
            after_state={"source_label": alias.source_label, "status": alias.status, "unit": alias.organizational_unit_id},
        )
