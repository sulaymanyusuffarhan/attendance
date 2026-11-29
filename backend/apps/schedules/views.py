"""
Working Schedules, Schedule Assignments, Weekly Shift Planning & Publishing, and Holiday API views.
"""
from datetime import datetime, timedelta

from django.db.models import Count
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from apps.core.models import Role
from apps.core.permissions import (
    ActiveChangedPasswordPermission,
    assert_has_permission,
    can_access_employee,
    can_manage_unit,
    filter_employees_by_scope,
    get_user_scope,
)
from apps.core.services import notify_roles, notify_users, record_audit
from apps.organization.models import Employee, OrganizationalUnit

from .models import (
    PublicHoliday,
    ScheduleAssignment,
    WeeklyShiftAssignment,
    WeeklyShiftPlan,
    WorkSchedule,
    seed_default_schedules_and_holidays,
)
from .serializers import (
    PublicHolidaySerializer,
    ScheduleAssignmentSerializer,
    WeeklyShiftAssignmentSerializer,
    WeeklyShiftPlanSerializer,
    WorkScheduleSerializer,
)
from .services import detect_shift_conflicts, upsert_weekly_shift_assignment


class WorkScheduleViewSet(viewsets.ModelViewSet):
    queryset = WorkSchedule.objects.all()
    serializer_class = WorkScheduleSerializer
    permission_classes = [ActiveChangedPasswordPermission]
    filterset_fields = ["category", "is_shift_template", "is_active", "crosses_midnight"]

    def get_queryset(self):
        if not WorkSchedule.objects.filter(code="SCHED_E").exists():
            seed_default_schedules_and_holidays()
        return WorkSchedule.objects.all()

    def perform_create(self, serializer):
        assert_has_permission(self.request.user, ["schedules.manage_templates"])
        sched = serializer.save()
        record_audit(
            actor=self.request.user,
            action="SCHEDULE_TEMPLATE_CREATED",
            module="SCHEDULES",
            target_type="WorkSchedule",
            target_id=sched.id,
            request=self.request,
            after_state={"code": sched.code, "name": sched.name},
        )

    def perform_update(self, serializer):
        assert_has_permission(self.request.user, ["schedules.manage_templates"])
        sched = serializer.save()
        record_audit(
            actor=self.request.user,
            action="SCHEDULE_TEMPLATE_UPDATED",
            module="SCHEDULES",
            target_type="WorkSchedule",
            target_id=sched.id,
            request=self.request,
            after_state={
                "code": sched.code,
                "start_time": str(sched.start_time),
                "end_time": str(sched.end_time),
                "grace_minutes": sched.grace_minutes,
            },
        )


class ScheduleAssignmentViewSet(viewsets.ModelViewSet):
    serializer_class = ScheduleAssignmentSerializer
    permission_classes = [ActiveChangedPasswordPermission]
    filterset_fields = ["employee", "schedule"]

    def get_queryset(self):
        emp_ids = filter_employees_by_scope(Employee.objects.all(), self.request.user).values_list("id", flat=True)
        return ScheduleAssignment.objects.filter(employee_id__in=emp_ids).select_related(
            "employee", "schedule", "assigned_by"
        )

    def create(self, request, *args, **kwargs):
        assert_has_permission(request.user, ["schedules.manage_templates", "hr.manage_employees", "schedules.manage_weekly_shifts"])
        emp_id = request.data.get("employee")
        sched_id = request.data.get("schedule")
        eff_str = request.data.get("effective_from")
        reason = request.data.get("reason") or "Schedule assignment"

        emp = Employee.objects.filter(pk=emp_id).first()
        sched = WorkSchedule.objects.filter(pk=sched_id).first()
        if not emp or not sched:
            return Response({"detail": "Valid employee and schedule are required."}, status=400)
        if not can_access_employee(request.user, emp.id):
            raise PermissionDenied("Employee is outside your authorized organizational scope.")

        eff_date = datetime.strptime(eff_str, "%Y-%m-%d").date() if eff_str else timezone.localdate()
        rec = ScheduleAssignment.assign_schedule(
            employee=emp,
            schedule=sched,
            effective_from=eff_date,
            actor=request.user,
            reason=reason,
        )
        # Re-evaluate attendance ONLY from effective_from onward, preserving all earlier historical days
        from apps.operations.engine import recalculate_attendance_for_period
        from apps.operations.models import AttendanceDailySummary

        max_existing = (
            AttendanceDailySummary.objects.filter(employee=emp, attendance_date__gte=eff_date)
            .order_by("-attendance_date")
            .values_list("attendance_date", flat=True)
            .first()
        )
        if max_existing and max_existing >= eff_date:
            recalculate_attendance_for_period(
                start_date=eff_date,
                end_date=max_existing,
                employees=[emp],
            )
        record_audit(
            actor=request.user,
            action="EMPLOYEE_SCHEDULE_ASSIGNED",
            module="SCHEDULES",
            target_type="ScheduleAssignment",
            target_id=rec.id,
            request=request,
            after_state={"employee": emp.personnel_no, "schedule": sched.code, "effective_from": str(eff_date)},
        )
        return Response(ScheduleAssignmentSerializer(rec).data, status=status.HTTP_201_CREATED)

    def destroy(self, request, *args, **kwargs):
        raise PermissionDenied(
            "Historical schedule assignments cannot be deleted. Record a new effective-dated schedule assignment instead."
        )


class WeeklyShiftPlanViewSet(viewsets.ModelViewSet):
    serializer_class = WeeklyShiftPlanSerializer
    permission_classes = [ActiveChangedPasswordPermission]
    filterset_fields = ["organizational_unit", "week_start_date", "status"]

    def get_queryset(self):
        qs = (
            WeeklyShiftPlan.objects.select_related(
                "organizational_unit", "created_by", "published_by"
            )
            .annotate(assignment_count=Count("assignments"))
            .order_by("-week_start_date", "-id")
        )
        scope = get_user_scope(self.request.user)
        if scope.is_institutional:
            return qs
        if scope.unit_ids:
            return qs.filter(organizational_unit_id__in=scope.unit_ids)
        if scope.self_employee_id:
            return qs.filter(assignments__employee_id=scope.self_employee_id).distinct()
        return qs.none()

    def perform_create(self, serializer):
        assert_has_permission(self.request.user, ["schedules.manage_weekly_shifts"])
        unit = serializer.validated_data["organizational_unit"]
        if not can_manage_unit(self.request.user, unit.id):
            raise PermissionDenied("Organizational unit is outside your authorized scope.")
        plan = serializer.save(
            created_by=self.request.user,
            revision_history=[
                {
                    "timestamp": timezone.now().isoformat(),
                    "actor": self.request.user.username,
                    "action": "PLAN_CREATED",
                }
            ],
        )
        record_audit(
            actor=self.request.user,
            action="SHIFT_PLAN_CREATED",
            module="SCHEDULES",
            target_type="WeeklyShiftPlan",
            target_id=plan.id,
            request=self.request,
            after_state={"unit": unit.code, "week_start_date": str(plan.week_start_date)},
        )

    @action(detail=True, methods=["post"], url_path="submit-approval")
    def submit_for_approval(self, request, pk=None):
        assert_has_permission(request.user, ["schedules.manage_weekly_shifts"])
        plan: WeeklyShiftPlan = self.get_object()
        if not can_manage_unit(request.user, plan.organizational_unit_id):
            raise PermissionDenied("Unit is outside your authorized scope.")
        plan.status = "PENDING_APPROVAL"
        hist = list(plan.revision_history or [])
        hist.append({"timestamp": timezone.now().isoformat(), "actor": request.user.username, "action": "SUBMITTED_FOR_APPROVAL"})
        plan.revision_history = hist
        plan.save(update_fields=["status", "revision_history", "updated_at"])
        notify_roles(
            [Role.SECTION_MANAGER, Role.SHIFT_COORDINATOR, Role.HR_ADMIN],
            title=f"Weekly Shift Plan Pending Approval ({plan.organizational_unit.name})",
            message=f"{request.user.username} submitted weekly shift plan starting {plan.week_start_date} for approval.",
            category="SHIFT",
            link_path="/schedules",
            unit_id=plan.organizational_unit_id,
        )
        return Response(WeeklyShiftPlanSerializer(plan).data)

    @action(detail=True, methods=["post"], url_path="publish")
    def publish(self, request, pk=None):
        assert_has_permission(request.user, ["schedules.manage_weekly_shifts", "schedules.manage_templates"])
        plan: WeeklyShiftPlan = self.get_object()
        if not can_manage_unit(request.user, plan.organizational_unit_id):
            raise PermissionDenied("Unit is outside your authorized scope.")

        roles = request.user.role_codes()
        # Team Lead alone submits for approval unless also holding Shift Coordinator / Section Manager / HR Admin
        if Role.TEAM_LEAD in roles and not (
            roles & {Role.SHIFT_COORDINATOR, Role.SECTION_MANAGER, Role.DIRECTOR, Role.HR_ADMIN, Role.SYSTEM_ADMIN}
        ):
            raise PermissionDenied("Team Leads must submit weekly shift plans for supervisor/coordinator approval before publishing.")

        was_published = plan.status in {"PUBLISHED", "REVISED"}
        plan.status = "REVISED" if was_published else "PUBLISHED"
        if was_published:
            plan.revision_number += 1
        plan.published_by = request.user
        plan.published_at = timezone.now()
        hist = list(plan.revision_history or [])
        hist.append(
            {
                "timestamp": timezone.now().isoformat(),
                "actor": request.user.username,
                "action": plan.status,
                "revision": plan.revision_number,
            }
        )
        plan.revision_history = hist
        plan.save()

        plan.assignments.update(is_published=True)
        recipients = [
            a.employee.user
            for a in plan.assignments.select_related("employee__user")
            if a.employee.user_id
        ]
        notify_users(
            recipients,
            title=f"Weekly Shift Schedule {'Revised' if was_published else 'Published'} ({plan.week_start_date})",
            message=(
                f"Weekly shift schedule for {plan.organizational_unit.name} "
                f"({plan.week_start_date} to {plan.week_end_date}) has been {plan.status.lower()}."
            ),
            category="SHIFT",
            link_path="/schedules",
        )
        record_audit(
            actor=request.user,
            action=f"SHIFT_PLAN_{plan.status}",
            module="SCHEDULES",
            target_type="WeeklyShiftPlan",
            target_id=plan.id,
            request=request,
        )
        return Response(WeeklyShiftPlanSerializer(plan).data)

    @action(detail=False, methods=["post"], url_path="copy-week")
    def copy_week(self, request):
        assert_has_permission(request.user, ["schedules.manage_weekly_shifts"])
        unit_id = request.data.get("organizational_unit")
        src_str = request.data.get("source_week_start")
        dst_str = request.data.get("target_week_start")
        if not (unit_id and src_str and dst_str):
            return Response({"detail": "organizational_unit, source_week_start, and target_week_start are required."}, status=400)

        unit = OrganizationalUnit.objects.filter(pk=unit_id).first()
        if not unit or not can_manage_unit(request.user, unit.id):
            raise PermissionDenied("Target unit not found or outside authorized scope.")

        src_start = datetime.strptime(src_str, "%Y-%m-%d").date()
        dst_start = datetime.strptime(dst_str, "%Y-%m-%d").date()
        delta_days = (dst_start - src_start).days

        target_plan, _ = WeeklyShiftPlan.objects.get_or_create(
            organizational_unit=unit,
            week_start_date=dst_start,
            defaults={
                "week_end_date": dst_start + timedelta(days=6),
                "status": "DRAFT",
                "created_by": request.user,
            },
        )
        unit_desc = unit.get_descendant_ids()
        src_assignments = WeeklyShiftAssignment.objects.filter(
            shift_date__gte=src_start,
            shift_date__lte=src_start + timedelta(days=6),
            employee__primary_unit_id__in=unit_desc,
        ).select_related("employee", "schedule")

        copied_count = 0
        for item in src_assignments:
            upsert_weekly_shift_assignment(
                employee=item.employee,
                shift_date=item.shift_date + timedelta(days=delta_days),
                assignment_type=item.assignment_type,
                schedule=item.schedule,
                plan=target_plan,
                notes=f"Copied from week {src_start}",
                actor=request.user,
                is_published=False,
            )
            copied_count += 1

        record_audit(
            actor=request.user,
            action="SHIFT_WEEK_COPIED",
            module="SCHEDULES",
            target_type="WeeklyShiftPlan",
            target_id=target_plan.id,
            request=request,
            after_state={"source_week": src_str, "target_week": dst_str, "copied_count": copied_count},
        )
        return Response(
            {
                "plan": WeeklyShiftPlanSerializer(target_plan).data,
                "copied_count": copied_count,
            },
            status=status.HTTP_201_CREATED,
        )


class WeeklyShiftAssignmentViewSet(viewsets.ModelViewSet):
    serializer_class = WeeklyShiftAssignmentSerializer
    permission_classes = [ActiveChangedPasswordPermission]
    filterset_fields = ["plan", "employee", "shift_date", "assignment_type", "is_published"]

    def get_queryset(self):
        emp_ids = filter_employees_by_scope(Employee.objects.all(), self.request.user).values_list("id", flat=True)
        qs = WeeklyShiftAssignment.objects.filter(employee_id__in=emp_ids).select_related(
            "employee", "schedule", "updated_by", "plan"
        )
        start = self.request.query_params.get("date_from")
        end = self.request.query_params.get("date_to")
        unit_id = self.request.query_params.get("unit_id")
        if start:
            qs = qs.filter(shift_date__gte=start)
        if end:
            qs = qs.filter(shift_date__lte=end)
        if unit_id and str(unit_id).isdigit():
            desc = OrganizationalUnit.get_descendant_ids_for_many([int(unit_id)])
            qs = qs.filter(employee__primary_unit_id__in=desc)
        return qs

    def create(self, request, *args, **kwargs):
        assert_has_permission(request.user, ["schedules.manage_weekly_shifts"])
        emp = Employee.objects.filter(pk=request.data.get("employee")).first()
        if not emp:
            return Response({"detail": "Valid employee is required."}, status=400)
        if not can_manage_unit(request.user, emp.primary_unit_id):
            raise PermissionDenied("You cannot modify shift assignments outside your organizational scope.")

        shift_date = datetime.strptime(str(request.data["shift_date"]), "%Y-%m-%d").date()
        assignment_type = request.data.get("assignment_type", "SHIFT")
        sched_id = request.data.get("schedule")
        schedule = WorkSchedule.objects.filter(pk=sched_id).first() if sched_id else None
        if assignment_type in {"SHIFT", "TEMP_CHANGE"} and not schedule:
            return Response({"detail": "A WorkSchedule is required for SHIFT / TEMP_CHANGE assignments."}, status=400)

        confirm_conflict = bool(request.data.get("confirm_conflict", False))
        conflicts = detect_shift_conflicts(
            employee=emp,
            shift_date=shift_date,
            assignment_type=assignment_type,
            schedule=schedule,
        )
        if conflicts and not confirm_conflict:
            return Response(
                {
                    "detail": "Scheduling conflict detected. Review and confirm explicitly to proceed.",
                    "requires_confirmation": True,
                    "conflicts": conflicts,
                },
                status=status.HTTP_409_CONFLICT,
            )

        plan_id = request.data.get("plan")
        plan = WeeklyShiftPlan.objects.filter(pk=plan_id).first() if plan_id else None
        if plan is None:
            monday = shift_date - timedelta(days=shift_date.weekday())
            plan, _ = WeeklyShiftPlan.objects.get_or_create(
                organizational_unit=emp.primary_unit,
                week_start_date=monday,
                defaults={"week_end_date": monday + timedelta(days=6), "created_by": request.user},
            )

        rec = upsert_weekly_shift_assignment(
            employee=emp,
            shift_date=shift_date,
            assignment_type=assignment_type,
            schedule=schedule,
            plan=plan,
            notes=request.data.get("notes") or "",
            actor=request.user,
        )
        from apps.operations.engine import recalculate_attendance_for_period
        from apps.operations.models import AttendanceDailySummary

        if AttendanceDailySummary.objects.filter(
            employee=emp,
            attendance_date__gte=shift_date - timedelta(days=1),
            attendance_date__lte=shift_date + timedelta(days=1),
        ).exists():
            recalculate_attendance_for_period(
                start_date=shift_date - timedelta(days=1),
                end_date=shift_date + timedelta(days=1),
                employees=[emp],
            )
        record_audit(
            actor=request.user,
            action="WEEKLY_SHIFT_ASSIGNED",
            module="SCHEDULES",
            target_type="WeeklyShiftAssignment",
            target_id=rec.id,
            request=request,
            after_state={
                "employee": emp.personnel_no,
                "shift_date": str(shift_date),
                "assignment_type": assignment_type,
                "schedule": schedule.code if schedule else None,
                "confirmed_conflicts": len(conflicts),
            },
        )
        return Response(WeeklyShiftAssignmentSerializer(rec).data, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=["post"], url_path="bulk-assign")
    def bulk_assign(self, request):
        assert_has_permission(request.user, ["schedules.manage_weekly_shifts"])
        emp_ids = request.data.get("employees") or []
        dates_raw = request.data.get("dates") or []
        assignment_type = request.data.get("assignment_type", "SHIFT")
        sched_id = request.data.get("schedule")
        confirm_conflict = bool(request.data.get("confirm_conflict", False))
        notes = request.data.get("notes") or ""

        schedule = WorkSchedule.objects.filter(pk=sched_id).first() if sched_id else None
        if assignment_type in {"SHIFT", "TEMP_CHANGE"} and not schedule:
            return Response({"detail": "Schedule is required for SHIFT assignments."}, status=400)

        employees = list(Employee.objects.filter(pk__in=emp_ids).select_related("primary_unit", "user"))
        for emp in employees:
            if not can_manage_unit(request.user, emp.primary_unit_id):
                raise PermissionDenied(f"Employee {emp.personnel_no} is outside your organizational scope.")

        target_dates = [datetime.strptime(str(d), "%Y-%m-%d").date() for d in dates_raw]
        all_conflicts = []
        for emp in employees:
            for d in target_dates:
                c = detect_shift_conflicts(
                    employee=emp,
                    shift_date=d,
                    assignment_type=assignment_type,
                    schedule=schedule,
                )
                all_conflicts.extend(c)

        if all_conflicts and not confirm_conflict:
            return Response(
                {
                    "detail": "Scheduling conflicts detected in bulk assignment.",
                    "requires_confirmation": True,
                    "conflicts": all_conflicts,
                },
                status=status.HTTP_409_CONFLICT,
            )

        saved = []
        for emp in employees:
            for d in target_dates:
                monday = d - timedelta(days=d.weekday())
                plan, _ = WeeklyShiftPlan.objects.get_or_create(
                    organizational_unit=emp.primary_unit,
                    week_start_date=monday,
                    defaults={"week_end_date": monday + timedelta(days=6), "created_by": request.user},
                )
                rec = upsert_weekly_shift_assignment(
                    employee=emp,
                    shift_date=d,
                    assignment_type=assignment_type,
                    schedule=schedule,
                    plan=plan,
                    notes=notes,
                    actor=request.user,
                )
                saved.append(rec)

        if target_dates and employees:
            from apps.operations.engine import recalculate_attendance_for_period
            from apps.operations.models import AttendanceDailySummary

            min_d, max_d = min(target_dates) - timedelta(days=1), max(target_dates) + timedelta(days=1)
            if AttendanceDailySummary.objects.filter(
                employee__in=employees,
                attendance_date__gte=min_d,
                attendance_date__lte=max_d,
            ).exists():
                recalculate_attendance_for_period(
                    start_date=min_d,
                    end_date=max_d,
                    employees=employees,
                )

        record_audit(
            actor=request.user,
            action="WEEKLY_SHIFT_BULK_ASSIGNED",
            module="SCHEDULES",
            request=request,
            after_state={"count": len(saved), "assignment_type": assignment_type},
        )
        return Response(
            {"updated_count": len(saved), "assignments": WeeklyShiftAssignmentSerializer(saved, many=True).data},
            status=status.HTTP_201_CREATED,
        )


class PublicHolidayViewSet(viewsets.ModelViewSet):
    queryset = PublicHoliday.objects.select_related("office").all()
    serializer_class = PublicHolidaySerializer
    permission_classes = [ActiveChangedPasswordPermission]
    filterset_fields = ["holiday_date", "office", "is_recurring_annual"]

    def perform_create(self, serializer):
        assert_has_permission(self.request.user, ["schedules.manage_templates", "system.configure"])
        h = serializer.save()
        record_audit(actor=self.request.user, action="HOLIDAY_CREATED", module="SCHEDULES", target_type="PublicHoliday", target_id=h.id, request=self.request)
