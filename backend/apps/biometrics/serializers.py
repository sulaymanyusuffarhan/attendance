from rest_framework import serializers

from .models import (
    ExtractedAttendanceRecord,
    RawPunchTransaction,
    ReportProcessingJob,
    UploadedReport,
)


class ReportProcessingJobSerializer(serializers.ModelSerializer):
    triggered_by_username = serializers.CharField(source="triggered_by.username", read_only=True, default=None)

    class Meta:
        model = ReportProcessingJob
        fields = [
            "id",
            "report",
            "celery_task_id",
            "status",
            "extraction_method",
            "pages_processed",
            "rows_extracted",
            "matched_employees_count",
            "unmapped_personnel_count",
            "unmapped_department_count",
            "ambiguous_office_count",
            "duplicate_rows_count",
            "anomalies_detected_count",
            "missing_dates",
            "issues",
            "error_message",
            "triggered_by",
            "triggered_by_username",
            "started_at",
            "completed_at",
            "created_at",
        ]


class UploadedReportSerializer(serializers.ModelSerializer):
    uploaded_by_username = serializers.CharField(source="uploaded_by.username", read_only=True, default=None)
    approved_by_username = serializers.CharField(source="approved_by.username", read_only=True, default=None)
    latest_job = serializers.SerializerMethodField()

    class Meta:
        model = UploadedReport
        fields = [
            "id",
            "original_filename",
            "file_size_bytes",
            "sha256_hash",
            "source_system",
            "report_type",
            "reporting_period_start",
            "reporting_period_end",
            "status",
            "summary",
            "uploaded_by",
            "uploaded_by_username",
            "approved_by",
            "approved_by_username",
            "approved_at",
            "latest_job",
            "created_at",
            "updated_at",
        ]

    def get_latest_job(self, obj: UploadedReport):
        job = obj.processing_jobs.order_by("-created_at").first()
        return ReportProcessingJobSerializer(job).data if job else None


class ExtractedAttendanceRecordSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source="matched_employee.full_name", read_only=True, default=None)
    unit_name = serializers.CharField(source="resolved_unit.name", read_only=True, default=None)
    office_name = serializers.CharField(source="resolved_office.name", read_only=True, default=None)

    class Meta:
        model = ExtractedAttendanceRecord
        fields = [
            "id",
            "report",
            "page_number",
            "row_number",
            "source_department",
            "personnel_no",
            "source_first_name",
            "attendance_date",
            "first_check_in",
            "last_check_out",
            "source_device_id",
            "matched_employee",
            "employee_name",
            "resolved_unit",
            "unit_name",
            "resolved_office",
            "office_name",
            "office_ambiguous",
            "is_duplicate",
            "has_inconsistency",
        ]


class RawPunchTransactionSerializer(serializers.ModelSerializer):
    class Meta:
        model = RawPunchTransaction
        fields = "__all__"
