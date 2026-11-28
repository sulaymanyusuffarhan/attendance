from rest_framework import serializers

from .models import (
    ApprovalWorkflowStep,
    AttendanceAnomaly,
    AttendanceDailySummary,
    AttendanceExceptionRequest,
    AttendanceReview,
    LeaveRecord,
    OfficialDutyAssignment,
)


class OfficialDutyAssignmentSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source="employee.full_name", read_only=True)
    personnel_no = serializers.CharField(source="employee.personnel_no", read_only=True)
    unit_name = serializers.CharField(source="employee.primary_unit.name", read_only=True)
    office_name = serializers.CharField(source="employee.office.name", read_only=True)
    supervisor_name = serializers.CharField(source="responsible_supervisor.full_name", read_only=True, default=None)
    approved_by_username = serializers.CharField(source="approved_by.username", read_only=True, default=None)

    class Meta:
        model = OfficialDutyAssignment
        fields = [
            "id",
            "employee",
            "employee_name",
            "personnel_no",
            "unit_name",
            "office_name",
            "assignment_type",
            "title",
            "description",
            "destination",
            "region",
            "start_date",
            "end_date",
            "expected_return_date",
            "actual_return_date",
            "responsible_supervisor",
            "supervisor_name",
            "supporting_document",
            "status",
            "remarks",
            "version",
            "amendment_history",
            "created_by",
            "approved_by",
            "approved_by_username",
            "approved_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["status", "version", "amendment_history", "created_by", "approved_by", "approved_at"]

    def validate(self, attrs):
        start = attrs.get("start_date", getattr(self.instance, "start_date", None))
        end = attrs.get("end_date", getattr(self.instance, "end_date", None))
        if start and end and end < start:
            raise serializers.ValidationError("end_date cannot be earlier than start_date.")
        return attrs


class LeaveRecordSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source="employee.full_name", read_only=True)
    personnel_no = serializers.CharField(source="employee.personnel_no", read_only=True)
    unit_name = serializers.CharField(source="employee.primary_unit.name", read_only=True)
    approved_by_username = serializers.CharField(source="approved_by.username", read_only=True, default=None)

    class Meta:
        model = LeaveRecord
        fields = [
            "id",
            "employee",
            "employee_name",
            "personnel_no",
            "unit_name",
            "leave_type",
            "start_date",
            "end_date",
            "actual_return_date",
            "description",
            "supporting_document",
            "status",
            "remarks",
            "version",
            "amendment_history",
            "created_by",
            "approved_by",
            "approved_by_username",
            "approved_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["status", "version", "amendment_history", "created_by", "approved_by", "approved_at"]

    def validate(self, attrs):
        start = attrs.get("start_date", getattr(self.instance, "start_date", None))
        end = attrs.get("end_date", getattr(self.instance, "end_date", None))
        if start and end and end < start:
            raise serializers.ValidationError("end_date cannot be earlier than start_date.")
        return attrs


class AttendanceExceptionRequestSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source="employee.full_name", read_only=True)
    personnel_no = serializers.CharField(source="employee.personnel_no", read_only=True)
    unit_name = serializers.CharField(source="employee.primary_unit.name", read_only=True)
    submitted_by_username = serializers.CharField(source="submitted_by.username", read_only=True, default=None)
    approved_by_username = serializers.CharField(source="approved_by.username", read_only=True, default=None)
    workflow_steps = serializers.SerializerMethodField()

    class Meta:
        model = AttendanceExceptionRequest
        fields = [
            "id",
            "employee",
            "employee_name",
            "personnel_no",
            "unit_name",
            "submitted_by",
            "submitted_by_username",
            "is_on_behalf",
            "reason_category",
            "start_date",
            "end_date",
            "actual_return_date",
            "description",
            "supporting_attachment",
            "status",
            "approval_stage",
            "supervisor_verified_by",
            "supervisor_remarks",
            "approved_by",
            "approved_by_username",
            "approved_at",
            "hr_remarks",
            "version",
            "amendment_history",
            "workflow_steps",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "submitted_by",
            "is_on_behalf",
            "status",
            "approval_stage",
            "supervisor_verified_by",
            "approved_by",
            "approved_at",
            "version",
            "amendment_history",
        ]

    def get_workflow_steps(self, obj):
        steps = ApprovalWorkflowStep.objects.filter(
            target_type="EXCEPTION_REQUEST",
            target_id=obj.id,
        )
        return [
            {
                "step_order": s.step_order,
                "required_role": s.required_role,
                "decision": s.decision,
                "approver": s.approver.username if s.approver_id else None,
                "remarks": s.remarks,
                "decided_at": s.decided_at,
            }
            for s in steps
        ]

    def validate(self, attrs):
        start = attrs.get("start_date", getattr(self.instance, "start_date", None))
        end = attrs.get("end_date", getattr(self.instance, "end_date", None))
        if start and end and end < start:
            raise serializers.ValidationError("end_date cannot be earlier than start_date.")
        return attrs


class AttendanceDailySummarySerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source="employee.full_name", read_only=True)
    personnel_no = serializers.CharField(source="employee.personnel_no", read_only=True)
    office_name = serializers.CharField(source="office.name", read_only=True, default=None)
    unit_name = serializers.CharField(source="organizational_unit.name", read_only=True, default=None)
    schedule_name = serializers.CharField(source="assigned_schedule.name", read_only=True, default=None)
    schedule_code = serializers.CharField(source="assigned_schedule.code", read_only=True, default=None)

    class Meta:
        model = AttendanceDailySummary
        fields = [
            "id",
            "employee",
            "employee_name",
            "personnel_no",
            "attendance_date",
            "office",
            "office_name",
            "organizational_unit",
            "unit_name",
            "assigned_schedule",
            "schedule_name",
            "schedule_code",
            "scheduled_start",
            "scheduled_end",
            "is_overnight_shift",
            "first_check_in",
            "last_check_out",
            "paired_next_day_checkout",
            "attendance_status",
            "secondary_flags",
            "biometric_quality",
            "hr_review_status",
            "late_minutes",
            "early_departure_minutes",
            "worked_minutes",
            "official_duty",
            "leave_record",
            "approved_exception",
            "calculation_trace",
            "updated_at",
        ]


class AttendanceAnomalySerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source="employee.full_name", read_only=True, default=None)
    unit_name = serializers.CharField(source="employee.primary_unit.name", read_only=True, default=None)
    office_name = serializers.CharField(source="employee.office.name", read_only=True, default=None)
    resolved_by_username = serializers.CharField(source="resolved_by.username", read_only=True, default=None)

    class Meta:
        model = AttendanceAnomaly
        fields = [
            "id",
            "employee",
            "employee_name",
            "unit_name",
            "office_name",
            "daily_summary",
            "source_report",
            "personnel_no",
            "anomaly_date",
            "anomaly_type",
            "severity",
            "status",
            "description",
            "employee_explanation",
            "hr_resolution_notes",
            "resolved_by",
            "resolved_by_username",
            "resolved_at",
            "detected_at",
        ]


class AttendanceReviewSerializer(serializers.ModelSerializer):
    reviewer_username = serializers.CharField(source="reviewer.username", read_only=True, default=None)

    class Meta:
        model = AttendanceReview
        fields = [
            "id",
            "daily_summary",
            "anomaly",
            "reviewer",
            "reviewer_username",
            "action_taken",
            "previous_status",
            "new_status",
            "remarks",
            "created_at",
        ]
