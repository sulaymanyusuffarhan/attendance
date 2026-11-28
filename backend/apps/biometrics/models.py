"""
ZKTeco Biometric Report Upload, Processing Jobs, Extracted Attendance Records, and Future Raw Punch Transactions.
"""
from django.db import models


class UploadedReport(models.Model):
    STATUS_CHOICES = [
        ("UPLOADED", "Uploaded"),
        ("QUEUED", "Queued"),
        ("PROCESSING", "Processing"),
        ("PROCESSED", "Successfully Processed"),
        ("REQUIRES_VERIFICATION", "Requires Verification"),
        ("FAILED", "Failed"),
        ("APPROVED_FOR_HR", "Approved for HR Analysis"),
    ]

    file = models.FileField(upload_to="uploads/zkteco/%Y/%m/")
    original_filename = models.CharField(max_length=255)
    file_size_bytes = models.PositiveBigIntegerField(default=0)
    sha256_hash = models.CharField(max_length=64, unique=True, db_index=True)
    source_system = models.CharField(max_length=100, default="ZKTime Web 2.0.4.14958")
    report_type = models.CharField(max_length=60, default="FIRST_IN_LAST_OUT")
    reporting_period_start = models.DateField(null=True, blank=True, db_index=True)
    reporting_period_end = models.DateField(null=True, blank=True, db_index=True)
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default="UPLOADED", db_index=True)
    summary = models.JSONField(default=dict, blank=True)
    uploaded_by = models.ForeignKey(
        "core.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="uploaded_biometric_reports",
    )
    approved_by = models.ForeignKey(
        "core.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_biometric_reports",
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "uploaded_reports"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.original_filename} [{self.status}]"


class ReportProcessingJob(models.Model):
    STATUS_CHOICES = [
        ("QUEUED", "Queued"),
        ("RUNNING", "Running"),
        ("COMPLETED", "Completed"),
        ("COMPLETED_WITH_WARNINGS", "Completed With Verification Warnings"),
        ("FAILED", "Failed"),
    ]

    report = models.ForeignKey(
        UploadedReport,
        on_delete=models.CASCADE,
        related_name="processing_jobs",
    )
    celery_task_id = models.CharField(max_length=100, blank=True, default="")
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default="QUEUED")
    extraction_method = models.CharField(max_length=40, default="PDFPLUMBER_PYMUPDF")
    pages_processed = models.PositiveIntegerField(default=0)
    rows_extracted = models.PositiveIntegerField(default=0)
    matched_employees_count = models.PositiveIntegerField(default=0)
    unmapped_personnel_count = models.PositiveIntegerField(default=0)
    unmapped_department_count = models.PositiveIntegerField(default=0)
    ambiguous_office_count = models.PositiveIntegerField(default=0)
    duplicate_rows_count = models.PositiveIntegerField(default=0)
    anomalies_detected_count = models.PositiveIntegerField(default=0)
    missing_dates = models.JSONField(default=list, blank=True)
    issues = models.JSONField(default=list, blank=True)
    error_message = models.TextField(blank=True, default="")
    triggered_by = models.ForeignKey(
        "core.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="triggered_processing_jobs",
    )
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "report_processing_jobs"
        ordering = ["-created_at"]


class ExtractedAttendanceRecord(models.Model):
    """
    Immutable raw First-In-Last-Out row extracted from ZKTeco PDF report.
    Kept strictly separate from calculated AttendanceDailySummary records.
    """

    report = models.ForeignKey(
        UploadedReport,
        on_delete=models.CASCADE,
        related_name="extracted_records",
    )
    job = models.ForeignKey(
        ReportProcessingJob,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="extracted_records",
    )
    page_number = models.PositiveIntegerField(default=1)
    row_number = models.PositiveIntegerField(default=1)
    source_department = models.CharField(max_length=150, blank=True, default="", db_index=True)
    personnel_no = models.CharField(max_length=40, db_index=True)
    source_first_name = models.CharField(
        max_length=120,
        blank=True,
        default="",
        help_text="Raw ZKTeco 'First Name' column (often numeric or abbreviated; never trusted alone).",
    )
    attendance_date = models.DateField(db_index=True)
    first_check_in = models.TimeField(null=True, blank=True)
    last_check_out = models.TimeField(null=True, blank=True)
    source_device_id = models.CharField(max_length=80, blank=True, default="")

    matched_employee = models.ForeignKey(
        "organization.Employee",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="extracted_attendance_records",
    )
    resolved_unit = models.ForeignKey(
        "organization.OrganizationalUnit",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="extracted_attendance_records",
    )
    resolved_office = models.ForeignKey(
        "core.Office",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="extracted_attendance_records",
    )
    office_ambiguous = models.BooleanField(default=False, db_index=True)
    is_duplicate = models.BooleanField(default=False, db_index=True)
    has_inconsistency = models.BooleanField(default=False)
    raw_row_payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "attendance_records"
        ordering = ["attendance_date", "personnel_no", "id"]
        indexes = [
            models.Index(fields=["personnel_no", "attendance_date"]),
            models.Index(fields=["matched_employee", "attendance_date"]),
            models.Index(fields=["report", "is_duplicate"]),
        ]


class RawPunchTransaction(models.Model):
    """
    Future-ready transaction-level biometric punch table (supports direct ZKTeco ADMS / transaction exports).
    Never populated with fabricated punches when importing First-In-Last-Out PDFs.
    """

    TRANSACTION_TYPES = [
        ("CHECK_IN", "Check In"),
        ("CHECK_OUT", "Check Out"),
        ("BREAK_OUT", "Break Out"),
        ("BREAK_IN", "Break In"),
        ("OVERTIME_IN", "Overtime In"),
        ("OVERTIME_OUT", "Overtime Out"),
        ("UNSPECIFIED", "Unspecified Biometric Scan"),
    ]

    personnel_no = models.CharField(max_length=40, db_index=True)
    employee = models.ForeignKey(
        "organization.Employee",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="raw_punch_transactions",
    )
    punch_timestamp = models.DateTimeField(db_index=True)
    device_id = models.CharField(max_length=80, blank=True, default="", db_index=True)
    office = models.ForeignKey(
        "core.Office",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="raw_punch_transactions",
    )
    transaction_type = models.CharField(max_length=25, choices=TRANSACTION_TYPES, default="UNSPECIFIED")
    verify_mode = models.CharField(max_length=40, default="FINGERPRINT")
    source_reference = models.CharField(max_length=120, blank=True, default="")
    raw_payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "raw_punch_transactions"
        unique_together = [("personnel_no", "punch_timestamp", "device_id")]
        ordering = ["-punch_timestamp"]
