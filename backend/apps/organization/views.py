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
        assert_has_permission(self.request.user, ["hr.manage_employees", "system.configure"])
        inst: Employee = serializer.instance
        new_unit = serializer.validated_data.get("primary_unit", inst.primary_unit)
        new_office = serializer.validated_data.get("office", inst.office)
        new_sched = serializer.validated_data.get("default_schedule", inst.default_schedule)
        office_changed = new_office.id != inst.office_id
        unit_changed = new_unit.id != inst.primary_unit_id or office_changed
        sched_changed = (new_sched.id if new_sched else None) != inst.default_schedule_id

        sync_raw = self.request.data.get("sync_existing_attendance")
        sync_existing = True if sync_raw is None else str(sync_raw).lower() not in {"0", "false", "no"}

        directorate, section, subsection = resolve_unit_lineage(new_unit)
        updated = serializer.save(directorate=directorate, section=section, subsection=subsection)
        recomputed_name = " ".join(p for p in [updated.first_name, updated.middle_name, updated.surname] if p)
        if recomputed_name and recomputed_name != updated.full_name:
            updated.full_name = recomputed_name
            updated.save(update_fields=["full_name", "updated_at"])
        if updated.user_id:
            u = updated.user
            u.full_name = updated.full_name
            if updated.official_email:
                u.email = updated.official_email
            u.save(update_fields=["full_name", "email", "updated_at"])

        if unit_changed:
            if sync_existing:
                from apps.biometrics.models import ExtractedAttendanceRecord
                from apps.operations.models import AttendanceAnomaly, AttendanceDailySummary

                EmployeeAssignment.objects.filter(employee=updated, effective_to__isnull=True).update(
                    office=updated.office,
                    organizational_unit=updated.primary_unit,
                    job_title=updated.job_title,
                )
                AttendanceDailySummary.objects.filter(employee=updated).update(
                    office=updated.office,
                    organizational_unit=updated.primary_unit,
                )
                ExtractedAttendanceRecord.objects.filter(matched_employee=updated).update(
                    resolved_office=updated.office,
                    resolved_unit=updated.primary_unit,
                    office_ambiguous=False,
                )
                if office_changed:
                    AttendanceAnomaly.objects.filter(
                        employee=updated, anomaly_type="AMBIGUOUS_OFFICE"
                    ).exclude(status="RESOLVED").update(
                        status="RESOLVED",
                        hr_resolution_notes=f"Employee office updated to {updated.office.name}.",
                        resolved_at=timezone.now(),
                    )
            else:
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
            after_state={
                "personnel_no": updated.personnel_no,
                "office": updated.office.code,
                "unit": updated.primary_unit.code,
                "sync_existing_attendance": sync_existing,
            },
        )

    def _delete_employees_safely(self, employees: list[Employee]) -> dict:
        """
        Safely delete Employee records while preserving the currently authenticated user
        and any privileged admin User login accounts (detaching employee.user = None first
        so administrators are never locked out), clearing unit/manager pointers, and leaving
        ExtractedAttendanceRecord.matched_employee = NULL so re-importing a previous report
        automatically backfills ONLY the real staff sharing those Personnel IDs.
        """
        from django.db import transaction
        from apps.operations.models import AttendanceAnomaly

        if not employees:
            return {"deleted_count": 0, "deleted_personnel": [], "preserved_admin_logins": []}

        emp_ids = [e.id for e in employees]
        deleted_pnos = [e.personnel_no for e in employees]
        preserved_logins: list[str] = []
        disposable_user_ids: list[int] = []

        with transaction.atomic():
            OrganizationalUnit.objects.filter(head_employee_id__in=emp_ids).update(head_employee=None)
            Employee.objects.filter(reporting_manager_id__in=emp_ids).update(reporting_manager=None)
            EmployeeAssignment.objects.filter(reporting_manager_id__in=emp_ids).update(reporting_manager=None)
            AttendanceAnomaly.objects.filter(employee_id__in=emp_ids).delete()

            for emp in employees:
                if emp.user_id:
                    linked_user = emp.user
                    has_privileged_role = linked_user.user_roles.exclude(role__code="EMPLOYEE").exists()
                    keep_login = (
                        linked_user.id == self.request.user.id
                        or linked_user.is_superuser
                        or linked_user.is_staff
                        or has_privileged_role
                    )
                    emp.user = None
                    emp.save(update_fields=["user", "updated_at"])
                    if keep_login:
                        preserved_logins.append(linked_user.username)
                    else:
                        disposable_user_ids.append(linked_user.id)

            Employee.objects.filter(id__in=emp_ids).delete()
            if disposable_user_ids:
                from apps.core.models import User

                User.objects.filter(id__in=disposable_user_ids).delete()

        return {
            "deleted_count": len(emp_ids),
            "deleted_personnel": sorted(deleted_pnos),
            "preserved_admin_logins": sorted(set(preserved_logins)),
        }

    def perform_destroy(self, instance: Employee):
        assert_has_permission(self.request.user, ["hr.manage_employees", "system.configure"])
        pno = instance.personnel_no
        full_name = instance.full_name
        emp_id = instance.id
        res = self._delete_employees_safely([instance])
        record_audit(
            actor=self.request.user,
            action="EMPLOYEE_DELETED",
            module="EMPLOYEES",
            target_type="Employee",
            target_id=emp_id,
            request=self.request,
            after_state={"personnel_no": pno, "full_name": full_name, **res},
        )

    @action(detail=False, methods=["post"], url_path="purge-sample-data")
    def purge_sample_data(self, request):
        """
        Deletes all seeded demo/sample Employee profiles (@dev.tbc.local) and the seeded
        sample report (zkteco_filo_november_2026.pdf) while preserving admin login accounts
        and all real uploaded reports. Optionally auto-backfills real employees from existing
        uploaded reports if auto_backfill=true is passed, or leaves unlinked report rows ready
        so re-uploading the previous report imports ONLY those missing IDs.
        """
        assert_has_permission(request.user, ["hr.manage_employees", "system.configure"])
        from apps.biometrics.models import ExtractedAttendanceRecord, UploadedReport
        from apps.biometrics.services import backfill_missing_employees_for_report
        from apps.operations.models import AttendanceAnomaly, AttendanceDailySummary

        sample_emps = list(
            Employee.objects.filter(official_email__iendswith="@dev.tbc.local").select_related("user")
        )
        del_res = self._delete_employees_safely(sample_emps)

        sample_reports = list(
            UploadedReport.objects.filter(original_filename="zkteco_filo_november_2026.pdf")
        )
        deleted_sample_reports: list[str] = []
        for sr in sample_reports:
            deleted_sample_reports.append(sr.original_filename)
            AttendanceDailySummary.objects.filter(source_report=sr).delete()
            AttendanceAnomaly.objects.filter(source_report=sr).delete()
            sr.delete()

        auto_backfill = str(request.data.get("auto_backfill", "")).lower() in {"1", "true", "yes"}
        backfilled_reports = []
        if auto_backfill:
            real_reports_with_gaps = (
                UploadedReport.objects.filter(extracted_records__matched_employee__isnull=True)
                .distinct()
                .order_by("created_at")
            )
            for rep in real_reports_with_gaps:
                bf = backfill_missing_employees_for_report(rep.id, request.user.id)
                if bf["newly_created_count"] > 0 or bf["relinked_rows"] > 0:
                    backfilled_reports.append(bf)

        unlinked_pnos = sorted(
            set(
                ExtractedAttendanceRecord.objects.filter(matched_employee__isnull=True)
                .values_list("personnel_no", flat=True)
            )
        )

        payload = {
            **del_res,
            "deleted_sample_reports": deleted_sample_reports,
            "unlinked_report_personnel": unlinked_pnos,
            "backfilled_reports": backfilled_reports,
        }
        record_audit(
            actor=request.user,
            action="SAMPLE_DEMO_DATA_PURGED",
            module="EMPLOYEES",
            request=request,
            after_state=payload,
        )
        return Response(payload)

    @action(detail=False, methods=["post"], url_path="bulk-delete")
    def bulk_delete(self, request):
        assert_has_permission(request.user, ["hr.manage_employees", "system.configure"])
        emp_ids = request.data.get("employee_ids") or []
        if not isinstance(emp_ids, list) or not emp_ids:
            return Response({"detail": "Provide a non-empty list of 'employee_ids'."}, status=400)
        targets = list(Employee.objects.filter(id__in=emp_ids).select_related("user"))
        res = self._delete_employees_safely(targets)
        record_audit(
            actor=request.user,
            action="EMPLOYEES_BULK_DELETED",
            module="EMPLOYEES",
            request=request,
            after_state=res,
        )
        return Response(res)

    @action(detail=False, methods=["post"], url_path="bulk-update")
    def bulk_update(self, request):
        """
        Bulk update Office (e.g. Mikocheni <-> Tazara), Organizational Unit, and/or
        Default Schedule for selected employees, syncing existing attendance summaries
        immediately by default so analytics and office breakdowns reflect corrections at once.
        """
        assert_has_permission(request.user, ["hr.manage_employees", "system.configure"])
        from django.db import transaction
        from apps.biometrics.models import ExtractedAttendanceRecord
        from apps.operations.models import AttendanceAnomaly, AttendanceDailySummary
        from apps.schedules.models import ScheduleAssignment, WorkSchedule

        emp_ids = request.data.get("employee_ids") or []
        if not isinstance(emp_ids, list) or not emp_ids:
            return Response({"detail": "Provide a non-empty list of 'employee_ids'."}, status=400)

        new_office_id = request.data.get("office")
        new_unit_id = request.data.get("primary_unit")
        new_sched_id = request.data.get("default_schedule")
        sync_raw = request.data.get("sync_existing_attendance")
        sync_existing = True if sync_raw is None else str(sync_raw).lower() not in {"0", "false", "no"}

        new_office = Office.objects.filter(pk=new_office_id).first() if new_office_id else None
        new_unit = OrganizationalUnit.objects.filter(pk=new_unit_id).first() if new_unit_id else None
        new_sched = WorkSchedule.objects.filter(pk=new_sched_id).first() if new_sched_id else None

        if not any([new_office, new_unit, new_sched]):
            return Response(
                {"detail": "Specify at least one field to update: 'office', 'primary_unit', or 'default_schedule'."},
                status=400,
            )

        emp_qs = Employee.objects.filter(id__in=emp_ids)
        target_ids = list(emp_qs.values_list("id", flat=True))
        if not target_ids:
            return Response({"updated_count": 0})

        with transaction.atomic():
            emp_updates: dict = {}
            assign_updates: dict = {}
            summary_updates: dict = {}
            rec_updates: dict = {}

            if new_office:
                emp_updates["office"] = new_office
                assign_updates["office"] = new_office
                summary_updates["office"] = new_office
                rec_updates["resolved_office"] = new_office
                rec_updates["office_ambiguous"] = False

            if new_unit:
                directorate, section, subsection = resolve_unit_lineage(new_unit)
                emp_updates["primary_unit"] = new_unit
                emp_updates["directorate"] = directorate
                emp_updates["section"] = section
                emp_updates["subsection"] = subsection
                assign_updates["organizational_unit"] = new_unit
                summary_updates["organizational_unit"] = new_unit
                rec_updates["resolved_unit"] = new_unit

            if new_sched:
                emp_updates["default_schedule"] = new_sched

            emp_qs.update(**emp_updates)

            if sync_existing and assign_updates:
                EmployeeAssignment.objects.filter(
                    employee_id__in=target_ids, effective_to__isnull=True
                ).update(**assign_updates)
                AttendanceDailySummary.objects.filter(employee_id__in=target_ids).update(**summary_updates)
                ExtractedAttendanceRecord.objects.filter(matched_employee_id__in=target_ids).update(**rec_updates)
                if new_office:
                    AttendanceAnomaly.objects.filter(
                        employee_id__in=target_ids, anomaly_type="AMBIGUOUS_OFFICE"
                    ).exclude(status="RESOLVED").update(
                        status="RESOLVED",
                        hr_resolution_notes=f"Bulk office updated to {new_office.name}.",
                        resolved_at=timezone.now(),
                    )

            if new_sched:
                for emp in Employee.objects.filter(id__in=target_ids):
                    ScheduleAssignment.assign_schedule(
                        employee=emp,
                        schedule=new_sched,
                        effective_from=timezone.localdate(),
                        actor=request.user,
                        reason="Bulk default schedule update",
                    )

        payload = {
            "updated_count": len(target_ids),
            "office": new_office.name if new_office else None,
            "primary_unit": new_unit.name if new_unit else None,
            "default_schedule": new_sched.name if new_sched else None,
        }
        record_audit(
            actor=request.user,
            action="EMPLOYEES_BULK_UPDATED",
            module="EMPLOYEES",
            request=request,
            after_state=payload,
        )
        return Response(payload)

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

        only_missing = str(request.data.get("only_missing", "")).lower() in {"1", "true", "yes"}
        raw_pref_office = request.data.get("default_office_id")
        pref_office = (
            Office.objects.filter(pk=int(raw_pref_office)).first()
            if raw_pref_office and str(raw_pref_office).isdigit()
            else None
        )
        default_office = (
            pref_office
            or Office.objects.filter(code__icontains="MIKOCHENI").first()
            or Office.objects.filter(is_active=True).order_by("id").first()
        )
        hq_root = (
            OrganizationalUnit.objects.filter(parent__isnull=True).first()
            or OrganizationalUnit.objects.order_by("id").first()
        )

        # Prebuild exact + stripped numeric lookup so padded/unpadded IDs ('1' vs '000000001') match accurately
        exact_emp_lookup: dict[str, Employee] = {}
        stripped_emp_lookup: dict[str, list[Employee]] = {}
        for e in Employee.objects.select_related("user").all():
            exact_emp_lookup[e.personnel_no.strip()] = e
            if e.personnel_no.strip().isdigit():
                stripped_emp_lookup.setdefault(e.personnel_no.strip().lstrip("0") or "0", []).append(e)

        created_accounts = []
        updated_employees = []
        skipped_existing = 0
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

            existing_emp = exact_emp_lookup.get(personnel_no)
            if existing_emp is None and personnel_no.isdigit():
                cands = stripped_emp_lookup.get(personnel_no.lstrip("0") or "0", [])
                if len(cands) == 1:
                    existing_emp = cands[0]

            if existing_emp:
                if only_missing:
                    skipped_existing += 1
                    continue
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
            exact_emp_lookup[emp.personnel_no] = emp
            if emp.personnel_no.isdigit():
                stripped_emp_lookup.setdefault(emp.personnel_no.lstrip("0") or "0", []).append(emp)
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
                "skipped_existing_count": skipped_existing,
                "error_count": len(errors),
            },
        )
        return Response(
            {
                "imported_count": len(created_accounts),
                "updated_count": len(updated_employees),
                "skipped_existing_count": skipped_existing,
                "provisioned_accounts": created_accounts,
                "updated_employees": updated_employees,
                "errors": errors,
            },
            status=status.HTTP_201_CREATED if (created_accounts or updated_employees) else status.HTTP_200_OK,
        )


def _apply_alias_backfill(alias: DepartmentAlias) -> None:
    """
    When a ZKTeco DepartmentAlias is linked to an OrganizationalUnit and/or Default Office,
    immediately update extracted biometric rows, reassign auto-imported staff from that ZKTeco
    department, update their daily summaries, and resolve UNKNOWN_DEPARTMENT / AMBIGUOUS_OFFICE anomalies.
    """
    if alias.status not in {"CONFIRMED", "PROPOSED"}:
        return
    if not alias.organizational_unit_id and not alias.default_office_id:
        return

    from apps.biometrics.models import ExtractedAttendanceRecord
    from apps.operations.models import AttendanceAnomaly, AttendanceDailySummary
    from .services import resolve_unit_lineage

    target_unit = alias.organizational_unit
    target_office = alias.default_office
    src_label = alias.source_label.strip().upper()

    rec_updates: dict = {}
    if target_unit:
        rec_updates["resolved_unit"] = target_unit
    if target_office:
        rec_updates["resolved_office"] = target_office
        rec_updates["office_ambiguous"] = False
    if rec_updates:
        ExtractedAttendanceRecord.objects.filter(source_department__iexact=src_label).update(**rec_updates)

    if target_unit:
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

    if target_office:
        dept_emp_ids = list(
            ExtractedAttendanceRecord.objects.filter(
                source_department__iexact=src_label,
                matched_employee__isnull=False,
            )
            .values_list("matched_employee_id", flat=True)
            .distinct()
        )
        if dept_emp_ids:
            Employee.objects.filter(id__in=dept_emp_ids).update(office=target_office)
            EmployeeAssignment.objects.filter(
                employee_id__in=dept_emp_ids, effective_to__isnull=True
            ).update(office=target_office)
            AttendanceDailySummary.objects.filter(employee_id__in=dept_emp_ids).update(office=target_office)
            AttendanceAnomaly.objects.filter(
                employee_id__in=dept_emp_ids, anomaly_type="AMBIGUOUS_OFFICE"
            ).exclude(status="RESOLVED").update(
                status="RESOLVED",
                hr_resolution_notes=f"Office updated via ZKTeco department '{src_label}' default office ({target_office.name}).",
                resolved_at=timezone.now(),
            )

    if alias.status == "CONFIRMED" and target_unit:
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
