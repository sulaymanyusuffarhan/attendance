"""
Official Duty & Field Assignments, Leave Management, Self-Service Exception Requests,
Multi-Level Approvals, Employee Attendance Profile, Anomalies, and HR Review Centre API views.
"""
from datetime import date, datetime, timedelta

from django.db.models import Count, Q
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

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
from apps.organization.serializers import EmployeeSerializer
from apps.schedules.serializers import WeeklyShiftAssignmentSerializer

from .engine import recalculate_attendance_for_period
from .models import (
    ApprovalWorkflowStep,
    AttendanceAnomaly,
    AttendanceDailySummary,
    AttendanceExceptionRequest,
    AttendanceReview,
    LeaveRecord,
    OfficialDutyAssignment,
)
from .serializers import (
    AttendanceAnomalySerializer,
    AttendanceDailySummarySerializer,
    AttendanceExceptionRequestSerializer,
    AttendanceReviewSerializer,
    LeaveRecordSerializer,
    OfficialDutyAssignmentSerializer,
)


def _parse_iso_date(val) -> date | None:
    if not val:
        return None
    if isinstance(val, date):
        return val
    return datetime.strptime(str(val)[:10], "%Y-%m-%d").date()


class OfficialDutyViewSet(viewsets.ModelViewSet):
    serializer_class = OfficialDutyAssignmentSerializer
    permission_classes = [ActiveChangedPasswordPermission]
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    filterset_fields = ["employee", "assignment_type", "region", "status"]
    search_fields = ["title", "destination", "region", "employee__full_name", "employee__personnel_no"]

    def get_queryset(self):
        emp_ids = filter_employees_by_scope(Employee.objects.all(), self.request.user).values_list("id", flat=True)
        return OfficialDutyAssignment.objects.filter(employee_id__in=emp_ids).select_related(
            "employee__primary_unit",
            "employee__office",
            "responsible_supervisor",
            "approved_by",
        )

    def perform_create(self, serializer):
        emp: Employee = serializer.validated_data["employee"]
        user = self.request.user
        self_emp = getattr(user, "employee_profile", None)
        perms = user.permission_codes()

        if self_emp and self_emp.id == emp.id:
            initial_status = "SUBMITTED"
        else:
            assert_has_permission(user, ["duty.manage_assignments", "hr.approve_exceptions"])
            if not can_access_employee(user, emp.id):
                raise PermissionDenied("Employee is outside your authorized scope.")
            auto_approve = bool(self.request.data.get("auto_approve", False)) and (
                "hr.approve_exceptions" in perms or user.is_superuser
            )
            initial_status = "APPROVED" if auto_approve else "PENDING_REVIEW"

        duty = serializer.save(
            created_by=user,
            status=initial_status,
            approved_by=user if initial_status == "APPROVED" else None,
            approved_at=timezone.now() if initial_status == "APPROVED" else None,
            amendment_history=[
                {
                    "timestamp": timezone.now().isoformat(),
                    "actor": user.username,
                    "action": f"CREATED_{initial_status}",
                    "start_date": str(serializer.validated_data["start_date"]),
                    "end_date": str(serializer.validated_data["end_date"]),
                    "destination": serializer.validated_data["destination"],
                }
            ],
        )
        ApprovalWorkflowStep.objects.create(
            target_type="OFFICIAL_DUTY",
            target_id=duty.id,
            step_order=1,
            required_role=Role.HR_OFFICER,
            decision="APPROVED" if initial_status == "APPROVED" else "PENDING",
            approver=user if initial_status == "APPROVED" else None,
            decided_at=timezone.now() if initial_status == "APPROVED" else None,
        )
        if initial_status == "APPROVED":
            recalculate_attendance_for_period(
                start_date=duty.start_date,
                end_date=duty.end_date,
                employees=[emp],
            )
        if emp.user_id:
            notify_users(
                [emp.user],
                title=f"Official Duty Assignment Recorded: {duty.title}",
                message=f"Official duty to {duty.destination} ({duty.start_date} to {duty.end_date}) recorded [{duty.status}].",
                category="OFFICIAL_DUTY",
                link_path="/official-duty",
            )
        record_audit(
            actor=user,
            action="OFFICIAL_DUTY_CREATED",
            module="DUTY",
            target_type="OfficialDutyAssignment",
            target_id=duty.id,
            request=self.request,
            after_state={
                "employee": emp.personnel_no,
                "destination": duty.destination,
                "start_date": str(duty.start_date),
                "end_date": str(duty.end_date),
                "status": duty.status,
            },
        )

    def destroy(self, request, *args, **kwargs):
        raise PermissionDenied(
            "Official duty assignments cannot be deleted. Use the versioned amend/cancel action so historical audit records remain intact."
        )

    @action(detail=True, methods=["post"], url_path="decide")
    def decide(self, request, pk=None):
        assert_has_permission(request.user, ["hr.approve_exceptions"])
        duty: OfficialDutyAssignment = self.get_object()
        decision = (request.data.get("decision") or "").upper()
        remarks = request.data.get("remarks") or ""
        if decision not in {"APPROVED", "REJECTED", "ADDITIONAL_INFO_REQUIRED"}:
            return Response({"detail": "decision must be APPROVED, REJECTED, or ADDITIONAL_INFO_REQUIRED."}, status=400)

        prev_status = duty.status
        duty.status = decision
        duty.remarks = remarks or duty.remarks
        if decision == "APPROVED":
            duty.approved_by = request.user
            duty.approved_at = timezone.now()
        hist = list(duty.amendment_history or [])
        hist.append(
            {
                "timestamp": timezone.now().isoformat(),
                "actor": request.user.username,
                "action": f"DECISION_{decision}",
                "remarks": remarks,
            }
        )
        duty.amendment_history = hist
        duty.save()

        ApprovalWorkflowStep.objects.filter(target_type="OFFICIAL_DUTY", target_id=duty.id).update(
            decision="INFO_REQUESTED" if decision == "ADDITIONAL_INFO_REQUIRED" else decision,
            approver=request.user,
            remarks=remarks,
            decided_at=timezone.now(),
        )
        recalculate_attendance_for_period(
            start_date=duty.start_date,
            end_date=duty.end_date,
            employees=[duty.employee],
        )
        if duty.employee.user_id:
            notify_users(
                [duty.employee.user],
                title=f"Official Duty {decision.replace('_', ' ').title()}: {duty.title}",
                message=f"Your official duty ({duty.start_date} – {duty.end_date}) was updated to {decision}.",
                category="OFFICIAL_DUTY",
                link_path="/official-duty",
            )
        record_audit(
            actor=request.user,
            action=f"OFFICIAL_DUTY_{decision}",
            module="DUTY",
            target_type="OfficialDutyAssignment",
            target_id=duty.id,
            request=request,
            before_state={"status": prev_status},
            after_state={"status": duty.status, "remarks": remarks},
        )
        return Response(OfficialDutyAssignmentSerializer(duty).data)

    @action(detail=True, methods=["post"], url_path="amend")
    def amend(self, request, pk=None):
        """
        Supports extending, shortening, changing destination/description, recording actual return date,
        cancelling, or reopening an official duty assignment with full versioned audit history.
        """
        assert_has_permission(request.user, ["duty.manage_assignments", "hr.approve_exceptions"])
        duty: OfficialDutyAssignment = self.get_object()
        if not can_access_employee(request.user, duty.employee_id):
            raise PermissionDenied("Employee is outside your authorized scope.")

        old_min_date = duty.start_date
        old_max_date = duty.end_date
        before_snapshot = {
            "start_date": str(duty.start_date),
            "end_date": str(duty.end_date),
            "actual_return_date": str(duty.actual_return_date) if duty.actual_return_date else None,
            "destination": duty.destination,
            "description": duty.description,
            "remarks": duty.remarks,
            "status": duty.status,
        }

        action_type = (request.data.get("amendment_action") or "AMEND").upper()
        if "start_date" in request.data and request.data["start_date"]:
            duty.start_date = _parse_iso_date(request.data["start_date"])
        if "end_date" in request.data and request.data["end_date"]:
            duty.end_date = _parse_iso_date(request.data["end_date"])
        if "actual_return_date" in request.data:
            duty.actual_return_date = _parse_iso_date(request.data["actual_return_date"])
        if "destination" in request.data and request.data["destination"]:
            duty.destination = request.data["destination"]
        if "region" in request.data and request.data["region"]:
            duty.region = request.data["region"]
        additional_note = (request.data.get("additional_explanation") or "").strip()
        if additional_note:
            stamp = timezone.now().strftime("%Y-%m-%d %H:%M")
            entry = f"[{stamp} by {request.user.username}] {additional_note}"
            duty.description = f"{duty.description}\n{entry}".strip() if duty.description else entry
        elif "description" in request.data and request.data["description"]:
            # Preserve existing description in amendment_history while recording updated description
            duty.description = request.data["description"]
        if "remarks" in request.data and request.data["remarks"]:
            duty.remarks = request.data["remarks"]

        if duty.end_date < duty.start_date:
            return Response({"detail": "end_date cannot precede start_date."}, status=400)

        if action_type == "CANCEL":
            duty.status = "CANCELLED"
        elif action_type == "REOPEN":
            has_hr = "hr.approve_exceptions" in request.user.permission_codes() or request.user.is_superuser
            duty.status = "APPROVED" if has_hr else "PENDING_REVIEW"

        duty.version += 1
        hist = list(duty.amendment_history or [])
        hist.append(
            {
                "version": duty.version,
                "timestamp": timezone.now().isoformat(),
                "actor": request.user.username,
                "action": action_type,
                "remarks": request.data.get("remarks") or additional_note or "",
                "before": before_snapshot,
                "after": {
                    "start_date": str(duty.start_date),
                    "end_date": str(duty.end_date),
                    "actual_return_date": str(duty.actual_return_date) if duty.actual_return_date else None,
                    "destination": duty.destination,
                    "description": duty.description,
                    "status": duty.status,
                },
            }
        )
        duty.amendment_history = hist
        duty.save()

        recalc_start = min(old_min_date, duty.start_date)
        recalc_end = max(old_max_date, duty.end_date)
        recalculate_attendance_for_period(
            start_date=recalc_start,
            end_date=recalc_end,
            employees=[duty.employee],
        )
        if duty.employee.user_id:
            notify_users(
                [duty.employee.user],
                title=f"Official Duty Amended: {duty.title}",
                message=f"Your official duty assignment ({duty.destination}) was updated ({action_type}).",
                category="OFFICIAL_DUTY",
                link_path="/official-duty",
            )
        record_audit(
            actor=request.user,
            action=f"OFFICIAL_DUTY_{action_type}",
            module="DUTY",
            target_type="OfficialDutyAssignment",
            target_id=duty.id,
            request=request,
            before_state=before_snapshot,
            after_state=hist[-1]["after"],
        )
        return Response(OfficialDutyAssignmentSerializer(duty).data)


class LeaveRecordViewSet(viewsets.ModelViewSet):
    serializer_class = LeaveRecordSerializer
    permission_classes = [ActiveChangedPasswordPermission]
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    filterset_fields = ["employee", "leave_type", "status"]
    search_fields = ["employee__full_name", "employee__personnel_no", "description"]

    def get_queryset(self):
        emp_ids = filter_employees_by_scope(Employee.objects.all(), self.request.user).values_list("id", flat=True)
        return LeaveRecord.objects.filter(employee_id__in=emp_ids).select_related(
            "employee__primary_unit", "approved_by"
        )

    def perform_create(self, serializer):
        emp: Employee = serializer.validated_data["employee"]
        user = self.request.user
        self_emp = getattr(user, "employee_profile", None)
        perms = user.permission_codes()

        if self_emp and self_emp.id == emp.id:
            initial_status = "SUBMITTED"
        else:
            assert_has_permission(user, ["hr.approve_exceptions", "hr.manage_employees"])
            if not can_access_employee(user, emp.id):
                raise PermissionDenied("Employee is outside your authorized scope.")
            auto_approve = bool(self.request.data.get("auto_approve", True)) and (
                "hr.approve_exceptions" in perms or user.is_superuser
            )
            initial_status = "APPROVED" if auto_approve else "PENDING_REVIEW"

        rec = serializer.save(
            created_by=user,
            status=initial_status,
            approved_by=user if initial_status == "APPROVED" else None,
            approved_at=timezone.now() if initial_status == "APPROVED" else None,
            amendment_history=[
                {
                    "version": 1,
                    "timestamp": timezone.now().isoformat(),
                    "actor": user.username,
                    "action": f"CREATED_{initial_status}",
                }
            ],
        )
        if initial_status == "APPROVED":
            recalculate_attendance_for_period(
                start_date=rec.start_date,
                end_date=rec.end_date,
                employees=[emp],
            )
        record_audit(
            actor=user,
            action="LEAVE_RECORD_CREATED",
            module="LEAVE",
            target_type="LeaveRecord",
            target_id=rec.id,
            request=self.request,
            after_state={
                "employee": emp.personnel_no,
                "leave_type": rec.leave_type,
                "start_date": str(rec.start_date),
                "end_date": str(rec.end_date),
                "status": rec.status,
            },
        )

    @action(detail=True, methods=["post"], url_path="decide")
    def decide(self, request, pk=None):
        assert_has_permission(request.user, ["hr.approve_exceptions"])
        rec: LeaveRecord = self.get_object()
        decision = (request.data.get("decision") or "").upper()
        remarks = request.data.get("remarks") or ""
        if decision not in {"APPROVED", "REJECTED", "ADDITIONAL_INFO_REQUIRED", "CANCELLED"}:
            return Response({"detail": "Invalid decision."}, status=400)

        prev = rec.status
        rec.status = decision
        rec.remarks = remarks or rec.remarks
        if decision == "APPROVED":
            rec.approved_by = request.user
            rec.approved_at = timezone.now()
        rec.version += 1
        hist = list(rec.amendment_history or [])
        hist.append({"version": rec.version, "timestamp": timezone.now().isoformat(), "actor": request.user.username, "decision": decision, "remarks": remarks})
        rec.amendment_history = hist
        rec.save()

        recalculate_attendance_for_period(
            start_date=rec.start_date,
            end_date=rec.end_date,
            employees=[rec.employee],
        )
        if rec.employee.user_id:
            notify_users(
                [rec.employee.user],
                title=f"Leave Request {decision.title()}",
                message=f"Your {rec.get_leave_type_display()} ({rec.start_date} – {rec.end_date}) status is now {decision}.",
                category="LEAVE_EXCEPTION",
                link_path="/exceptions",
            )
        record_audit(
            actor=request.user,
            action=f"LEAVE_{decision}",
            module="LEAVE",
            target_type="LeaveRecord",
            target_id=rec.id,
            request=request,
            before_state={"status": prev},
            after_state={"status": decision},
        )
        return Response(LeaveRecordSerializer(rec).data)

    def destroy(self, request, *args, **kwargs):
        raise PermissionDenied(
            "Leave records cannot be deleted. Use the versioned amend action so historical records remain intact."
        )

    @action(detail=True, methods=["post"], url_path="amend")
    def amend(self, request, pk=None):
        assert_has_permission(request.user, ["hr.approve_exceptions", "duty.manage_assignments"])
        rec: LeaveRecord = self.get_object()
        if not can_access_employee(request.user, rec.employee_id):
            raise PermissionDenied("Employee is outside your authorized scope.")
        old_start, old_end = rec.start_date, rec.end_date
        before_snapshot = {
            "start_date": str(rec.start_date),
            "end_date": str(rec.end_date),
            "actual_return_date": str(rec.actual_return_date) if rec.actual_return_date else None,
            "description": rec.description,
            "status": rec.status,
        }
        action_type = (request.data.get("amendment_action") or "AMEND").upper()
        if request.data.get("start_date"):
            rec.start_date = _parse_iso_date(request.data["start_date"])
        if request.data.get("end_date"):
            rec.end_date = _parse_iso_date(request.data["end_date"])
        if "actual_return_date" in request.data:
            rec.actual_return_date = _parse_iso_date(request.data["actual_return_date"])
        additional_note = (request.data.get("additional_explanation") or "").strip()
        if additional_note:
            stamp = timezone.now().strftime("%Y-%m-%d %H:%M")
            entry = f"[{stamp} by {request.user.username}] {additional_note}"
            rec.description = f"{rec.description}\n{entry}".strip() if rec.description else entry
        if "remarks" in request.data and request.data["remarks"]:
            rec.remarks = request.data["remarks"]
        if rec.end_date < rec.start_date:
            return Response({"detail": "end_date cannot precede start_date."}, status=400)
        if action_type == "CANCEL":
            rec.status = "CANCELLED"
        rec.version += 1
        hist = list(rec.amendment_history or [])
        hist.append(
            {
                "version": rec.version,
                "timestamp": timezone.now().isoformat(),
                "actor": request.user.username,
                "action": action_type,
                "remarks": request.data.get("remarks") or additional_note or "",
                "before": before_snapshot,
                "after": {
                    "start_date": str(rec.start_date),
                    "end_date": str(rec.end_date),
                    "actual_return_date": str(rec.actual_return_date) if rec.actual_return_date else None,
                    "description": rec.description,
                    "status": rec.status,
                },
            }
        )
        rec.amendment_history = hist
        rec.save()
        recalculate_attendance_for_period(
            start_date=min(old_start, rec.start_date),
            end_date=max(old_end, rec.end_date),
            employees=[rec.employee],
        )
        record_audit(actor=request.user, action="LEAVE_AMENDED", module="LEAVE", target_type="LeaveRecord", target_id=rec.id, request=request)
        return Response(LeaveRecordSerializer(rec).data)


class AttendanceExceptionRequestViewSet(viewsets.ModelViewSet):
    serializer_class = AttendanceExceptionRequestSerializer
    permission_classes = [ActiveChangedPasswordPermission]
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    filterset_fields = ["employee", "reason_category", "status", "approval_stage"]
    search_fields = ["employee__full_name", "employee__personnel_no", "description"]

    def get_queryset(self):
        emp_ids = filter_employees_by_scope(Employee.objects.all(), self.request.user).values_list("id", flat=True)
        return AttendanceExceptionRequest.objects.filter(employee_id__in=emp_ids).select_related(
            "employee__primary_unit", "submitted_by", "approved_by"
        )

    def perform_create(self, serializer):
        user = self.request.user
        emp: Employee = serializer.validated_data["employee"]
        self_emp = getattr(user, "employee_profile", None)
        is_self = bool(self_emp and self_emp.id == emp.id)

        if not is_self:
            assert_has_permission(
                user,
                ["duty.submit_verification", "hr.review_attendance", "hr.approve_exceptions"],
            )
            if not can_access_employee(user, emp.id):
                raise PermissionDenied("Cannot submit attendance exception for an employee outside your scope.")

        is_draft = bool(self.request.data.get("save_as_draft", False))
        req_status = "DRAFT" if is_draft else "SUBMITTED"
        needs_sup_stage = bool(emp.reporting_manager_id and is_self)

        req_obj = serializer.save(
            submitted_by=user,
            is_on_behalf=(not is_self),
            status=req_status,
            approval_stage="SUPERVISOR" if needs_sup_stage else "HR",
            amendment_history=[
                {
                    "version": 1,
                    "timestamp": timezone.now().isoformat(),
                    "actor": user.username,
                    "action": f"CREATED_{req_status}",
                }
            ],
        )
        if needs_sup_stage:
            ApprovalWorkflowStep.objects.create(
                target_type="EXCEPTION_REQUEST",
                target_id=req_obj.id,
                step_order=1,
                required_role=Role.SECTION_MANAGER,
                decision="PENDING",
            )
        ApprovalWorkflowStep.objects.create(
            target_type="EXCEPTION_REQUEST",
            target_id=req_obj.id,
            step_order=2 if needs_sup_stage else 1,
            required_role=Role.HR_OFFICER,
            decision="PENDING",
        )

        if req_status == "SUBMITTED":
            recalculate_attendance_for_period(
                start_date=req_obj.start_date,
                end_date=req_obj.end_date,
                employees=[emp],
            )
            notify_roles(
                [Role.HR_ADMIN, Role.HR_OFFICER, Role.SECTION_MANAGER],
                title=f"Attendance Explanation Submitted ({emp.full_name})",
                message=f"{emp.full_name} submitted a {req_obj.get_reason_category_display()} for {req_obj.start_date} – {req_obj.end_date}.",
                category="LEAVE_EXCEPTION",
                link_path="/hr-review",
                unit_id=emp.primary_unit_id,
            )

        record_audit(
            actor=user,
            action="EXCEPTION_REQUEST_SUBMITTED",
            module="ATTENDANCE",
            target_type="AttendanceExceptionRequest",
            target_id=req_obj.id,
            request=self.request,
            after_state={
                "employee": emp.personnel_no,
                "reason_category": req_obj.reason_category,
                "status": req_obj.status,
                "is_on_behalf": req_obj.is_on_behalf,
            },
        )

    @action(detail=True, methods=["post"], url_path="supervisor-verify")
    def supervisor_verify(self, request, pk=None):
        assert_has_permission(request.user, ["duty.submit_verification", "hr.review_attendance", "hr.approve_exceptions"])
        req_obj: AttendanceExceptionRequest = self.get_object()
        if not can_manage_unit(request.user, req_obj.employee.primary_unit_id):
            raise PermissionDenied("Employee is outside your supervisory scope.")

        remarks = request.data.get("remarks") or "Verified by supervisor"
        req_obj.supervisor_verified_by = request.user
        req_obj.supervisor_remarks = remarks
        req_obj.status = "PENDING_REVIEW"
        req_obj.approval_stage = "HR"
        req_obj.save(
            update_fields=["supervisor_verified_by", "supervisor_remarks", "status", "approval_stage", "updated_at"]
        )
        ApprovalWorkflowStep.objects.filter(
            target_type="EXCEPTION_REQUEST",
            target_id=req_obj.id,
            step_order=1,
        ).update(decision="APPROVED", approver=request.user, remarks=remarks, decided_at=timezone.now())
        recalculate_attendance_for_period(
            start_date=req_obj.start_date,
            end_date=req_obj.end_date,
            employees=[req_obj.employee],
        )
        record_audit(
            actor=request.user,
            action="EXCEPTION_SUPERVISOR_VERIFIED",
            module="ATTENDANCE",
            target_type="AttendanceExceptionRequest",
            target_id=req_obj.id,
            request=request,
        )
        return Response(AttendanceExceptionRequestSerializer(req_obj).data)

    @action(detail=True, methods=["post"], url_path="decide")
    def decide(self, request, pk=None):
        """
        HR-only final decision endpoint. IT Administrators and standard Employees cannot approve HR exceptions.
        """
        assert_has_permission(request.user, ["hr.approve_exceptions"])
        req_obj: AttendanceExceptionRequest = self.get_object()
        decision = (request.data.get("decision") or "").upper()
        remarks = request.data.get("remarks") or ""
        if decision not in {"APPROVED", "REJECTED", "ADDITIONAL_INFO_REQUIRED", "CANCELLED"}:
            return Response(
                {"detail": "decision must be APPROVED, REJECTED, ADDITIONAL_INFO_REQUIRED, or CANCELLED."},
                status=400,
            )

        prev_status = req_obj.status
        req_obj.status = decision
        req_obj.hr_remarks = remarks
        req_obj.approval_stage = "COMPLETED" if decision in {"APPROVED", "REJECTED", "CANCELLED"} else "HR"
        if decision == "APPROVED":
            req_obj.approved_by = request.user
            req_obj.approved_at = timezone.now()
        req_obj.version += 1
        hist = list(req_obj.amendment_history or [])
        hist.append(
            {
                "version": req_obj.version,
                "timestamp": timezone.now().isoformat(),
                "actor": request.user.username,
                "decision": decision,
                "remarks": remarks,
            }
        )
        req_obj.amendment_history = hist
        req_obj.save()

        ApprovalWorkflowStep.objects.filter(
            target_type="EXCEPTION_REQUEST",
            target_id=req_obj.id,
        ).filter(decision="PENDING").update(
            decision="INFO_REQUESTED" if decision == "ADDITIONAL_INFO_REQUIRED" else decision,
            approver=request.user,
            remarks=remarks,
            decided_at=timezone.now(),
        )

        # Re-run deterministic attendance engine across affected dates
        recalculate_attendance_for_period(
            start_date=req_obj.start_date,
            end_date=req_obj.end_date,
            employees=[req_obj.employee],
        )

        if decision == "APPROVED":
            AttendanceAnomaly.objects.filter(
                employee=req_obj.employee,
                anomaly_date__gte=req_obj.start_date,
                anomaly_date__lte=req_obj.effective_end_date(),
            ).update(
                status="RESOLVED",
                hr_resolution_notes=remarks or f"Resolved via approved exception #{req_obj.id}",
                resolved_by=request.user,
                resolved_at=timezone.now(),
            )

        if req_obj.employee.user_id:
            notify_users(
                [req_obj.employee.user],
                title=f"Attendance Request {decision.replace('_', ' ').title()}",
                message=(
                    f"Your {req_obj.get_reason_category_display()} ({req_obj.start_date} – {req_obj.end_date}) "
                    f"was updated to {decision}. {remarks}"
                ),
                category="LEAVE_EXCEPTION",
                link_path="/exceptions",
            )

        record_audit(
            actor=request.user,
            action=f"EXCEPTION_REQUEST_{decision}",
            module="ATTENDANCE",
            target_type="AttendanceExceptionRequest",
            target_id=req_obj.id,
            request=request,
            before_state={"status": prev_status},
            after_state={"status": decision, "remarks": remarks},
        )
        return Response(AttendanceExceptionRequestSerializer(req_obj).data)

    def destroy(self, request, *args, **kwargs):
        raise PermissionDenied(
            "Attendance exception requests and explanations cannot be deleted. Use the versioned amend/cancel action so previous history is preserved."
        )

    @action(detail=True, methods=["post"], url_path="amend")
    def amend(self, request, pk=None):
        req_obj: AttendanceExceptionRequest = self.get_object()
        self_emp = getattr(request.user, "employee_profile", None)
        is_self = bool(self_emp and self_emp.id == req_obj.employee_id)
        if not is_self:
            assert_has_permission(
                request.user,
                ["hr.approve_exceptions", "duty.manage_assignments", "duty.submit_verification", "hr.review_attendance"],
            )
            if not can_access_employee(request.user, req_obj.employee_id):
                raise PermissionDenied("Employee is outside your authorized scope.")

        old_start, old_end = req_obj.start_date, req_obj.end_date
        before_snapshot = {
            "start_date": str(req_obj.start_date),
            "end_date": str(req_obj.end_date),
            "actual_return_date": str(req_obj.actual_return_date) if req_obj.actual_return_date else None,
            "description": req_obj.description,
            "status": req_obj.status,
            "hr_remarks": req_obj.hr_remarks,
        }

        action_type = (request.data.get("amendment_action") or "AMENDED").upper()
        if request.data.get("start_date"):
            req_obj.start_date = _parse_iso_date(request.data["start_date"])
        if request.data.get("end_date"):
            req_obj.end_date = _parse_iso_date(request.data["end_date"])
        if "actual_return_date" in request.data:
            req_obj.actual_return_date = _parse_iso_date(request.data["actual_return_date"])
        if req_obj.end_date < req_obj.start_date:
            return Response({"detail": "end_date cannot precede start_date."}, status=400)

        # Append follow-up explanation without deleting previous explanation text!
        additional_exp = (request.data.get("additional_explanation") or "").strip()
        if additional_exp:
            stamp = timezone.now().strftime("%Y-%m-%d %H:%M")
            entry = f"[{stamp} by {request.user.username}] {additional_exp}"
            req_obj.description = f"{req_obj.description}\n{entry}".strip() if req_obj.description else entry
            if req_obj.status == "ADDITIONAL_INFO_REQUIRED":
                req_obj.status = "PENDING_REVIEW"

        if "hr_remarks" in request.data and request.data["hr_remarks"]:
            if "hr.approve_exceptions" in request.user.permission_codes() or request.user.is_superuser:
                req_obj.hr_remarks = request.data["hr_remarks"]
        if action_type == "CANCEL":
            req_obj.status = "CANCELLED"

        req_obj.version += 1
        hist = list(req_obj.amendment_history or [])
        hist.append(
            {
                "version": req_obj.version,
                "timestamp": timezone.now().isoformat(),
                "actor": request.user.username,
                "action": action_type,
                "remarks": request.data.get("remarks") or additional_exp or request.data.get("hr_remarks") or "",
                "before": before_snapshot,
                "after": {
                    "start_date": str(req_obj.start_date),
                    "end_date": str(req_obj.end_date),
                    "actual_return_date": str(req_obj.actual_return_date) if req_obj.actual_return_date else None,
                    "description": req_obj.description,
                    "status": req_obj.status,
                },
            }
        )
        req_obj.amendment_history = hist
        req_obj.save()
        recalculate_attendance_for_period(
            start_date=min(old_start, req_obj.start_date),
            end_date=max(old_end, req_obj.end_date),
            employees=[req_obj.employee],
        )
        record_audit(
            actor=request.user,
            action="EXCEPTION_REQUEST_AMENDED",
            module="ATTENDANCE",
            target_type="AttendanceExceptionRequest",
            target_id=req_obj.id,
            request=request,
            before_state=before_snapshot,
            after_state={"version": req_obj.version, "action": action_type},
        )
        return Response(AttendanceExceptionRequestSerializer(req_obj).data)


class AttendanceDailySummaryViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = AttendanceDailySummarySerializer
    permission_classes = [ActiveChangedPasswordPermission]
    filterset_fields = [
        "employee",
        "office",
        "organizational_unit",
        "assigned_schedule",
        "attendance_status",
        "biometric_quality",
        "hr_review_status",
    ]
    search_fields = ["employee__full_name", "employee__personnel_no"]

    def get_queryset(self):
        emp_ids = filter_employees_by_scope(Employee.objects.all(), self.request.user).values_list("id", flat=True)
        qs = AttendanceDailySummary.objects.filter(employee_id__in=emp_ids).select_related(
            "employee", "office", "organizational_unit", "assigned_schedule"
        )
        year = self.request.query_params.get("year")
        month = self.request.query_params.get("month")
        unit_subtree = self.request.query_params.get("unit_subtree")
        date_from = self.request.query_params.get("date_from")
        date_to = self.request.query_params.get("date_to")

        if year and str(year).isdigit():
            qs = qs.filter(attendance_date__year=int(year))
        if month and str(month).isdigit():
            qs = qs.filter(attendance_date__month=int(month))
        if date_from:
            qs = qs.filter(attendance_date__gte=date_from)
        if date_to:
            qs = qs.filter(attendance_date__lte=date_to)
        if unit_subtree and str(unit_subtree).isdigit():
            desc = OrganizationalUnit.get_descendant_ids_for_many([int(unit_subtree)])
            qs = qs.filter(organizational_unit_id__in=desc)
        return qs


class AttendanceAnomalyViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = AttendanceAnomalySerializer
    permission_classes = [ActiveChangedPasswordPermission]
    filterset_fields = ["employee", "anomaly_type", "severity", "status", "source_report"]
    search_fields = ["personnel_no", "description", "employee__full_name"]

    def get_queryset(self):
        user = self.request.user
        scope = get_user_scope(user)
        qs = AttendanceAnomaly.objects.select_related("employee__primary_unit", "employee__office", "resolved_by")
        if scope.is_institutional or "biometrics.manage_imports" in user.permission_codes():
            base = qs
        else:
            emp_ids = filter_employees_by_scope(Employee.objects.all(), user).values_list("id", flat=True)
            base = qs.filter(employee_id__in=emp_ids)

        year = self.request.query_params.get("year")
        month = self.request.query_params.get("month")
        if year and str(year).isdigit():
            base = base.filter(anomaly_date__year=int(year))
        if month and str(month).isdigit():
            base = base.filter(anomaly_date__month=int(month))
        return base

    @action(detail=True, methods=["post"], url_path="explain")
    def submit_explanation(self, request, pk=None):
        anomaly: AttendanceAnomaly = self.get_object()
        if not anomaly.employee_id or not can_access_employee(request.user, anomaly.employee_id):
            raise PermissionDenied("You cannot submit an explanation for this anomaly.")
        explanation = (request.data.get("explanation") or "").strip()
        if not explanation:
            return Response({"detail": "Explanation text is required."}, status=400)

        stamp = timezone.now().strftime("%Y-%m-%d %H:%M")
        formatted_entry = f"[{stamp} by {request.user.username}] {explanation}"
        if anomaly.employee_explanation:
            anomaly.employee_explanation = f"{anomaly.employee_explanation}\n{formatted_entry}"
        else:
            anomaly.employee_explanation = formatted_entry
        anomaly.status = "EXPLANATION_SUBMITTED"
        anomaly.save(update_fields=["employee_explanation", "status"])

        # Append to existing AttendanceExceptionRequest for this employee+date if present, otherwise create one
        reason_map = {
            "IDENTICAL_TIMESTAMPS": "IDENTICAL_TIMESTAMPS",
            "MISSING_CHECK_IN": "MISSING_CHECK_IN",
            "MISSING_CHECK_OUT": "MISSING_CHECK_OUT",
        }
        existing_exc = (
            AttendanceExceptionRequest.objects.filter(
                employee=anomaly.employee,
                start_date=anomaly.anomaly_date,
                end_date=anomaly.anomaly_date,
            )
            .exclude(status="CANCELLED")
            .order_by("-id")
            .first()
        )
        if existing_exc:
            prev_desc = existing_exc.description
            existing_exc.description = f"{prev_desc}\n{formatted_entry}".strip() if prev_desc else formatted_entry
            existing_exc.version += 1
            hist = list(existing_exc.amendment_history or [])
            hist.append(
                {
                    "version": existing_exc.version,
                    "timestamp": timezone.now().isoformat(),
                    "actor": request.user.username,
                    "action": "EXPLANATION_APPENDED",
                    "remarks": explanation,
                    "before": {"description": prev_desc},
                    "after": {"description": existing_exc.description},
                }
            )
            existing_exc.amendment_history = hist
            if existing_exc.status == "ADDITIONAL_INFO_REQUIRED":
                existing_exc.status = "PENDING_REVIEW"
            existing_exc.save()
        else:
            AttendanceExceptionRequest.objects.create(
                employee=anomaly.employee,
                submitted_by=request.user,
                is_on_behalf=(getattr(request.user, "employee_profile", None) != anomaly.employee),
                reason_category=reason_map.get(anomaly.anomaly_type, "OTHER"),
                start_date=anomaly.anomaly_date,
                end_date=anomaly.anomaly_date,
                description=formatted_entry,
                status="SUBMITTED",
            )
        if anomaly.daily_summary_id:
            AttendanceDailySummary.objects.filter(pk=anomaly.daily_summary_id).update(
                hr_review_status="EXPLANATION_SUBMITTED"
            )
        record_audit(
            actor=request.user,
            action="ANOMALY_EXPLANATION_SUBMITTED",
            module="ATTENDANCE",
            target_type="AttendanceAnomaly",
            target_id=anomaly.id,
            request=request,
        )
        return Response(AttendanceAnomalySerializer(anomaly).data)

    @action(detail=True, methods=["post"], url_path="resolve")
    def resolve_anomaly(self, request, pk=None):
        assert_has_permission(request.user, ["hr.review_attendance", "hr.approve_exceptions"])
        anomaly: AttendanceAnomaly = self.get_object()
        resolution_status = (request.data.get("status") or "RESOLVED").upper()
        if resolution_status not in {"RESOLVED", "DISMISSED", "UNDER_REVIEW"}:
            return Response({"detail": "status must be RESOLVED, DISMISSED, or UNDER_REVIEW."}, status=400)
        notes = request.data.get("notes") or ""
        new_attendance_status = request.data.get("new_attendance_status")

        prev_status = anomaly.status
        anomaly.status = resolution_status
        anomaly.hr_resolution_notes = notes
        if resolution_status in {"RESOLVED", "DISMISSED"}:
            anomaly.resolved_by = request.user
            anomaly.resolved_at = timezone.now()
        anomaly.save()

        if anomaly.daily_summary_id:
            ds = anomaly.daily_summary
            old_att = ds.attendance_status
            if resolution_status in {"RESOLVED", "DISMISSED"}:
                ds.hr_review_status = "VERIFIED_RESOLVED"
                if new_attendance_status:
                    ds.attendance_status = new_attendance_status
                ds.save()
            AttendanceReview.objects.create(
                daily_summary=ds,
                anomaly=anomaly,
                reviewer=request.user,
                action_taken=f"ANOMALY_{resolution_status}",
                previous_status=old_att,
                new_status=ds.attendance_status,
                remarks=notes or f"Anomaly marked {resolution_status}",
            )

        record_audit(
            actor=request.user,
            action=f"ANOMALY_{resolution_status}",
            module="ATTENDANCE",
            target_type="AttendanceAnomaly",
            target_id=anomaly.id,
            request=request,
            before_state={"status": prev_status},
            after_state={"status": resolution_status, "notes": notes},
        )
        return Response(AttendanceAnomalySerializer(anomaly).data)


class AttendanceReviewViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = AttendanceReview.objects.select_related("reviewer", "daily_summary", "anomaly").all()
    serializer_class = AttendanceReviewSerializer
    permission_classes = [ActiveChangedPasswordPermission]


class EmployeeAttendanceProfileView(APIView):
    """
    Comprehensive Individual Employee Attendance Profile (Section 15).
    Strictly enforces RBAC & organizational scoping so employees only access their own profile.
    """

    permission_classes = [ActiveChangedPasswordPermission]

    def get(self, request, employee_id: int = None):
        target_id = employee_id
        if target_id is None:
            emp_prof = getattr(request.user, "employee_profile", None)
            if not emp_prof:
                return Response({"detail": "Current user does not have an associated employee profile."}, status=404)
            target_id = emp_prof.id

        if not can_access_employee(request.user, target_id):
            raise PermissionDenied("You are not authorized to view another employee's attendance profile.")

        emp = Employee.objects.select_related(
            "user",
            "office",
            "primary_unit",
            "directorate",
            "section",
            "subsection",
            "reporting_manager",
            "default_schedule",
        ).filter(pk=target_id).first()
        if not emp:
            return Response({"detail": "Employee not found."}, status=404)

        from apps.analytics.performance import (
            aggregate_employee_daily_stats,
            compute_performance_metrics,
            resolve_date_window,
        )
        from apps.biometrics.models import UploadedReport

        latest_rep = (
            UploadedReport.objects.filter(reporting_period_start__isnull=False)
            .exclude(status__in=["FAILED", "QUEUED", "PROCESSING"])
            .order_by("-created_at")
            .first()
        )
        def_yr = latest_rep.reporting_period_start.year if latest_rep else timezone.localdate().year
        def_mo = latest_rep.reporting_period_start.month if latest_rep else timezone.localdate().month

        start_dt, end_dt, year, month, date_range_meta = resolve_date_window(
            request.query_params, default_year=def_yr, default_month=def_mo
        )

        daily_qs = (
            AttendanceDailySummary.objects.filter(
                employee=emp,
                attendance_date__gte=start_dt,
                attendance_date__lte=end_dt,
            )
            .select_related("assigned_schedule", "office", "organizational_unit")
            .order_by("attendance_date")
        )

        status_breakdown = {
            row["attendance_status"]: row["cnt"]
            for row in daily_qs.values("attendance_status").annotate(cnt=Count("id"))
        }
        quality_breakdown = {
            row["biometric_quality"]: row["cnt"]
            for row in daily_qs.values("biometric_quality").annotate(cnt=Count("id"))
        }
        review_breakdown = {
            row["hr_review_status"]: row["cnt"]
            for row in daily_qs.values("hr_review_status").annotate(cnt=Count("id"))
        }

        emp_stats_map = aggregate_employee_daily_stats(daily_qs)
        performance_summary = compute_performance_metrics(emp_stats_map.get(emp.id))

        daily_list = list(daily_qs)
        daily_timeline = []
        weekly_buckets: dict[str, dict] = {}
        for d in daily_list:
            att_dt = d.attendance_date
            w_hours = round((d.worked_minutes or 0) / 60.0, 2)
            daily_timeline.append(
                {
                    "date": att_dt.isoformat(),
                    "worked_hours": w_hours,
                    "late_minutes": d.late_minutes or 0,
                    "attendance_status": d.attendance_status,
                    "biometric_quality": d.biometric_quality,
                    "check_in": d.first_check_in.strftime("%H:%M") if d.first_check_in else None,
                    "check_out": d.last_check_out.strftime("%H:%M") if d.last_check_out else None,
                }
            )
            monday_dt = att_dt - timedelta(days=att_dt.weekday())
            wk_key = monday_dt.isoformat()
            wb = weekly_buckets.setdefault(
                wk_key,
                {
                    "week_start": wk_key,
                    "on_time": 0,
                    "late": 0,
                    "duty_or_leave": 0,
                    "incomplete_or_missing": 0,
                    "worked_hours": 0.0,
                },
            )
            wb["worked_hours"] = round(wb["worked_hours"] + w_hours, 2)
            if d.attendance_status in {"ON_TIME", "PRESENT"}:
                wb["on_time"] += 1
            elif d.attendance_status in {"LATE", "LATE_AND_EARLY", "EARLY_DEPARTURE"}:
                wb["late"] += 1
            elif d.attendance_status in {"OFFICIAL_DUTY", "APPROVED_LEAVE", "APPROVED_PERMISSION"}:
                wb["duty_or_leave"] += 1
            elif d.attendance_status not in {"REST_DAY", "PUBLIC_HOLIDAY"}:
                wb["incomplete_or_missing"] += 1

        status_chart = [
            {"status": k, "label": k.replace("_", " "), "count": v}
            for k, v in sorted(status_breakdown.items(), key=lambda kv: -kv[1])
        ]

        shifts = emp.weekly_shift_assignments.filter(
            shift_date__gte=start_dt,
            shift_date__lte=end_dt,
        ).select_related("schedule")

        duties = emp.official_duties.filter(
            start_date__lte=end_dt,
            end_date__gte=start_dt,
        ).order_by("-start_date")[:50]

        leaves = emp.leave_records.filter(
            start_date__lte=end_dt,
            end_date__gte=start_dt,
        ).order_by("-start_date")[:50]

        exceptions = emp.exception_requests.order_by("-created_at")[:30]
        anomalies = emp.attendance_anomalies.filter(
            anomaly_date__gte=start_dt,
            anomaly_date__lte=end_dt,
        ).order_by("-anomaly_date")

        return Response(
            {
                "employee": EmployeeSerializer(emp).data,
                "period": {"year": year, "month": month},
                "date_range": date_range_meta,
                "performance_summary": performance_summary,
                "visualizations": {
                    "status_chart": status_chart,
                    "daily_timeline": daily_timeline,
                    "weekly_breakdown": list(weekly_buckets.values()),
                },
                "monthly_summary": {
                    "total_evaluated_days": len(daily_list),
                    "status_breakdown": status_breakdown,
                    "biometric_quality_breakdown": quality_breakdown,
                    "hr_review_breakdown": review_breakdown,
                },
                "daily_records": AttendanceDailySummarySerializer(daily_list, many=True).data,
                "weekly_shifts": WeeklyShiftAssignmentSerializer(shifts, many=True).data,
                "official_duties": OfficialDutyAssignmentSerializer(duties, many=True).data,
                "leave_records": LeaveRecordSerializer(leaves, many=True).data,
                "exception_requests": AttendanceExceptionRequestSerializer(exceptions, many=True).data,
                "anomalies": AttendanceAnomalySerializer(anomalies, many=True).data,
            }
        )
