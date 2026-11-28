"""
Official Duty & Travel, Leave Records, Attendance Exception Requests, Multi-Level Approval Workflows,
Attendance Daily Summaries, Attendance Anomalies, and HR Reviews.
"""
from django.core.exceptions import PermissionDenied
from django.db import models


REQUEST_STATUS_CHOICES = [
    ("DRAFT", "Draft"),
    ("SUBMITTED", "Submitted"),
    ("PENDING_REVIEW", "Pending Review"),
    ("ADDITIONAL_INFO_REQUIRED", "Additional Information Required"),
    ("APPROVED", "Approved"),
    ("REJECTED", "Rejected"),
    ("CANCELLED", "Cancelled"),
    ("AMENDED", "Amended"),
]


class OfficialDutyAssignment(models.Model):
    TYPE_CHOICES = [
        ("OUTSIDE_BROADCASTING", "Outside Broadcasting (OB)"),
        ("FIELD_REPORTING", "Field Reporting"),
        ("PRODUCTION", "Television & Radio Production Assignment"),
        ("DEVELOPMENT_ACTIVITY", "Development Activity"),
        ("REGIONAL_ASSIGNMENT", "Regional Assignment"),
        ("STAKEHOLDER_ENGAGEMENT", "Stakeholder Engagement"),
        ("OFFICIAL_MEETING", "Official Meeting"),
        ("PROJECT_IMPLEMENTATION", "Project Implementation"),
        ("TECHNICAL_INSTALLATION", "Technical Installation & Maintenance"),
        ("REGIONAL_TRAVEL", "Official Travel to Other Regions"),
        ("OTHER", "Other Approved Institutional Activity"),
    ]

    employee = models.ForeignKey(
        "organization.Employee",
        on_delete=models.CASCADE,
        related_name="official_duties",
    )
    assignment_type = models.CharField(max_length=40, choices=TYPE_CHOICES, db_index=True)
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True, default="")
    destination = models.CharField(max_length=160)
    region = models.CharField(max_length=100, default="Dar es Salaam", db_index=True)
    start_date = models.DateField(db_index=True)
    end_date = models.DateField(db_index=True)
    expected_return_date = models.DateField(null=True, blank=True)
    actual_return_date = models.DateField(
        null=True,
        blank=True,
        help_text="Recorded when employee returns earlier or later than originally scheduled.",
    )
    responsible_supervisor = models.ForeignKey(
        "organization.Employee",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="supervised_official_duties",
    )
    supporting_document = models.FileField(
        upload_to="attachments/official_duty/%Y/%m/",
        null=True,
        blank=True,
    )
    status = models.CharField(max_length=30, choices=REQUEST_STATUS_CHOICES, default="SUBMITTED", db_index=True)
    remarks = models.TextField(blank=True, default="")
    version = models.PositiveIntegerField(default=1)
    amendment_history = models.JSONField(default=list, blank=True)
    created_by = models.ForeignKey(
        "core.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_official_duties",
    )
    approved_by = models.ForeignKey(
        "core.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_official_duties",
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "official_duty_assignments"
        ordering = ["-start_date", "-id"]
        indexes = [
            models.Index(fields=["employee", "status", "start_date", "end_date"]),
        ]

    def effective_end_date(self):
        """If employee returned early, effective duty coverage ends on actual_return_date."""
        if self.actual_return_date and self.actual_return_date < self.end_date:
            return self.actual_return_date
        return self.end_date

    def delete(self, *args, **kwargs):
        raise PermissionDenied("Official duty records cannot be deleted silently; use cancel or amend actions.")


class LeaveRecord(models.Model):
    LEAVE_TYPE_CHOICES = [
        ("ANNUAL_LEAVE", "Annual Leave"),
        ("SICK_LEAVE", "Sick Leave"),
        ("COMPASSIONATE_LEAVE", "Compassionate Leave"),
        ("PERSONAL_PERMISSION", "Approved Personal Permission"),
        ("TRAINING", "Training / Study Leave"),
        ("MATERNITY_PATERNITY", "Maternity / Paternity Leave"),
        ("OTHER_APPROVED", "Other Institutionally Approved Leave"),
    ]

    employee = models.ForeignKey(
        "organization.Employee",
        on_delete=models.CASCADE,
        related_name="leave_records",
    )
    leave_type = models.CharField(max_length=40, choices=LEAVE_TYPE_CHOICES, db_index=True)
    start_date = models.DateField(db_index=True)
    end_date = models.DateField(db_index=True)
    actual_return_date = models.DateField(null=True, blank=True)
    description = models.TextField(blank=True, default="")
    supporting_document = models.FileField(
        upload_to="attachments/leave/%Y/%m/",
        null=True,
        blank=True,
    )
    status = models.CharField(max_length=30, choices=REQUEST_STATUS_CHOICES, default="SUBMITTED", db_index=True)
    remarks = models.TextField(blank=True, default="")
    version = models.PositiveIntegerField(default=1)
    amendment_history = models.JSONField(default=list, blank=True)
    created_by = models.ForeignKey(
        "core.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_leave_records",
    )
    approved_by = models.ForeignKey(
        "core.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_leave_records",
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "leave_records"
        ordering = ["-start_date", "-id"]
        indexes = [
            models.Index(fields=["employee", "status", "start_date", "end_date"]),
        ]

    def effective_end_date(self):
        if self.actual_return_date and self.actual_return_date < self.end_date:
            return self.actual_return_date
        return self.end_date


class AttendanceExceptionRequest(models.Model):
    REASON_CHOICES = [
        ("MISSING_CHECK_IN", "Missing Check-In Explanation"),
        ("MISSING_CHECK_OUT", "Missing Check-Out Explanation"),
        ("IDENTICAL_TIMESTAMPS", "Identical First-In & Last-Out Explanation"),
        ("BIOMETRIC_DEVICE_PROBLEM", "Biometric Device Problem"),
        ("LATE_ARRIVAL", "Late Arrival Explanation"),
        ("EARLY_DEPARTURE", "Early Departure Explanation"),
        ("ANNUAL_LEAVE", "Annual Leave Request"),
        ("SICK_LEAVE", "Sick Leave Request"),
        ("COMPASSIONATE_LEAVE", "Compassionate Leave Request"),
        ("OFFICIAL_DUTY", "Official Duty / Field Assignment"),
        ("PERSONAL_PERMISSION", "Approved Personal Permission"),
        ("TRAINING", "Training"),
        ("TRAVEL", "Official Travel"),
        ("OTHER", "Other Attendance Explanation"),
    ]

    STAGE_CHOICES = [
        ("SUPERVISOR", "Pending Supervisor Verification"),
        ("HR", "Pending HR Approval"),
        ("COMPLETED", "Decision Completed"),
    ]

    employee = models.ForeignKey(
        "organization.Employee",
        on_delete=models.CASCADE,
        related_name="exception_requests",
    )
    submitted_by = models.ForeignKey(
        "core.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="submitted_exception_requests",
    )
    is_on_behalf = models.BooleanField(default=False)
    reason_category = models.CharField(max_length=40, choices=REASON_CHOICES, db_index=True)
    start_date = models.DateField(db_index=True)
    end_date = models.DateField(db_index=True)
    actual_return_date = models.DateField(null=True, blank=True)
    description = models.TextField()
    supporting_attachment = models.FileField(
        upload_to="attachments/exceptions/%Y/%m/",
        null=True,
        blank=True,
    )
    status = models.CharField(max_length=30, choices=REQUEST_STATUS_CHOICES, default="SUBMITTED", db_index=True)
    approval_stage = models.CharField(max_length=20, choices=STAGE_CHOICES, default="HR")
    supervisor_verified_by = models.ForeignKey(
        "core.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="supervisor_verified_requests",
    )
    supervisor_remarks = models.TextField(blank=True, default="")
    approved_by = models.ForeignKey(
        "core.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="hr_decided_exception_requests",
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    hr_remarks = models.TextField(blank=True, default="")
    version = models.PositiveIntegerField(default=1)
    amendment_history = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "attendance_exception_requests"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["employee", "status", "start_date", "end_date"]),
        ]

    def effective_end_date(self):
        if self.actual_return_date and self.actual_return_date < self.end_date:
            return self.actual_return_date
        return self.end_date


class ApprovalWorkflowStep(models.Model):
    TARGET_TYPES = [
        ("EXCEPTION_REQUEST", "Attendance Exception Request"),
        ("LEAVE_RECORD", "Leave Record"),
        ("OFFICIAL_DUTY", "Official Duty Assignment"),
    ]
    DECISION_CHOICES = [
        ("PENDING", "Pending"),
        ("APPROVED", "Approved"),
        ("REJECTED", "Rejected"),
        ("INFO_REQUESTED", "Additional Information Requested"),
        ("AMENDED", "Amended"),
    ]

    target_type = models.CharField(max_length=30, choices=TARGET_TYPES, db_index=True)
    target_id = models.PositiveBigIntegerField(db_index=True)
    step_order = models.PositiveSmallIntegerField(default=1)
    required_role = models.CharField(max_length=50)
    decision = models.CharField(max_length=25, choices=DECISION_CHOICES, default="PENDING")
    approver = models.ForeignKey(
        "core.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="workflow_decisions",
    )
    remarks = models.TextField(blank=True, default="")
    decided_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "approval_workflows"
        ordering = ["target_type", "target_id", "step_order"]
        indexes = [
            models.Index(fields=["target_type", "target_id"]),
        ]


class AttendanceDailySummary(models.Model):
    """
    Deterministic daily evaluation for each employee.
    Separates:
      1. attendance_status (compliance & authorized activity classification)
      2. biometric_quality (data quality of biometric capture)
      3. hr_review_status (HR verification lifecycle)
    """

    STATUS_CHOICES = [
        ("ON_TIME", "On Time"),
        ("PRESENT", "Present"),
        ("LATE", "Late"),
        ("EARLY_DEPARTURE", "Early Departure"),
        ("MISSING_CHECK_IN", "Missing Check-In"),
        ("MISSING_CHECK_OUT", "Missing Check-Out"),
        ("IDENTICAL_TIMESTAMPS", "Identical Timestamps – Requires Verification"),
        ("SINGLE_BIOMETRIC_RECORD", "Single Biometric Record"),
        ("NO_BIOMETRIC_RECORD", "No Biometric Record"),
        ("OFFICIAL_DUTY", "Official Duty"),
        ("APPROVED_LEAVE", "Approved Leave"),
        ("APPROVED_PERMISSION", "Approved Permission"),
        ("REST_DAY", "Rest Day"),
        ("PUBLIC_HOLIDAY", "Public Holiday"),
        ("INCOMPLETE_RECORD", "Incomplete Record"),
        ("PENDING_HR_VERIFICATION", "Pending HR Verification"),
    ]

    QUALITY_CHOICES = [
        ("COMPLETE", "Complete In/Out Pair"),
        ("OVERNIGHT_PAIRED", "Complete Overnight Shift Pair"),
        ("IDENTICAL_TIMESTAMPS", "Identical First-In & Last-Out"),
        ("MISSING_CHECK_IN", "Missing Check-In"),
        ("MISSING_CHECK_OUT", "Missing Check-Out"),
        ("NO_BIOMETRIC_RECORD", "No Biometric Record"),
        ("INCONSISTENT_SEQUENCE", "Impossible / Inconsistent Time Sequence"),
        ("NOT_APPLICABLE", "Non-Working Day / Exempt"),
    ]

    REVIEW_CHOICES = [
        ("NOT_REQUIRED", "Verification Not Required"),
        ("PENDING_HR_VERIFICATION", "Pending HR Verification"),
        ("EXPLANATION_SUBMITTED", "Employee Explanation Submitted"),
        ("SUPERVISOR_VERIFIED", "Supervisor Verified – Pending HR"),
        ("VERIFIED_RESOLVED", "Verified & Resolved by HR"),
    ]

    employee = models.ForeignKey(
        "organization.Employee",
        on_delete=models.CASCADE,
        related_name="daily_attendance_summaries",
    )
    attendance_date = models.DateField(db_index=True)
    office = models.ForeignKey(
        "core.Office",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="daily_attendance_summaries",
    )
    organizational_unit = models.ForeignKey(
        "organization.OrganizationalUnit",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="daily_attendance_summaries",
    )
    assigned_schedule = models.ForeignKey(
        "schedules.WorkSchedule",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="daily_attendance_summaries",
    )
    scheduled_start = models.TimeField(null=True, blank=True)
    scheduled_end = models.TimeField(null=True, blank=True)
    is_overnight_shift = models.BooleanField(default=False)

    first_check_in = models.TimeField(null=True, blank=True)
    last_check_out = models.TimeField(null=True, blank=True)
    paired_next_day_checkout = models.BooleanField(default=False)

    attendance_status = models.CharField(max_length=35, choices=STATUS_CHOICES, db_index=True)
    secondary_flags = models.JSONField(default=list, blank=True)
    biometric_quality = models.CharField(max_length=30, choices=QUALITY_CHOICES, db_index=True)
    hr_review_status = models.CharField(max_length=30, choices=REVIEW_CHOICES, default="NOT_REQUIRED", db_index=True)

    late_minutes = models.PositiveIntegerField(default=0)
    early_departure_minutes = models.PositiveIntegerField(default=0)
    worked_minutes = models.PositiveIntegerField(default=0)

    official_duty = models.ForeignKey(
        OfficialDutyAssignment,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="applied_daily_summaries",
    )
    leave_record = models.ForeignKey(
        LeaveRecord,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="applied_daily_summaries",
    )
    approved_exception = models.ForeignKey(
        AttendanceExceptionRequest,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="applied_daily_summaries",
    )
    calculation_trace = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "attendance_daily_summaries"
        unique_together = [("employee", "attendance_date")]
        ordering = ["-attendance_date", "employee__personnel_no"]
        indexes = [
            models.Index(fields=["attendance_date", "attendance_status"]),
            models.Index(fields=["office", "attendance_date"]),
            models.Index(fields=["organizational_unit", "attendance_date"]),
            models.Index(fields=["hr_review_status", "attendance_date"]),
        ]


class AttendanceAnomaly(models.Model):
    TYPE_CHOICES = [
        ("IDENTICAL_TIMESTAMPS", "Identical First-In & Last-Out Timestamps"),
        ("MISSING_CHECK_IN", "Missing Check-In"),
        ("MISSING_CHECK_OUT", "Missing Check-Out"),
        ("MISSING_BIOMETRIC_RECORD", "Missing Biometric Record on Scheduled Day"),
        ("DUPLICATE_RECORD", "Duplicate Biometric Row"),
        ("IMPOSSIBLE_TIME_SEQUENCE", "Impossible Time Sequence"),
        ("UNMAPPED_EMPLOYEE", "Unmapped Personnel Number"),
        ("UNKNOWN_DEPARTMENT", "Unknown ZKTeco Department Label"),
        ("AMBIGUOUS_OFFICE", "Ambiguous Office Identification"),
        ("SHIFT_CONFLICT", "Shift Turnaround / Overlap Conflict"),
        ("MISSING_SCHEDULE", "Missing Employee Schedule Assignment"),
        ("OVERNIGHT_INCONSISTENCY", "Overnight Shift Checkout Inconsistency"),
        ("MISSING_REPORTING_DATE", "Missing Reporting Date in Uploaded Report"),
        ("REPEATED_ANOMALY", "Repeated Unresolved Employee Anomalies"),
    ]

    SEVERITY_CHOICES = [
        ("LOW", "Low"),
        ("MEDIUM", "Medium"),
        ("HIGH", "High"),
    ]

    STATUS_CHOICES = [
        ("OPEN", "Open – Pending Verification"),
        ("EXPLANATION_SUBMITTED", "Employee Explanation Submitted"),
        ("UNDER_REVIEW", "Under HR Investigation"),
        ("RESOLVED", "Verified & Resolved"),
        ("DISMISSED", "Dismissed (Valid Institutional Reason)"),
    ]

    employee = models.ForeignKey(
        "organization.Employee",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="attendance_anomalies",
    )
    daily_summary = models.ForeignKey(
        AttendanceDailySummary,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="anomalies",
    )
    source_report = models.ForeignKey(
        "biometrics.UploadedReport",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="anomalies",
    )
    personnel_no = models.CharField(max_length=40, blank=True, default="", db_index=True)
    anomaly_date = models.DateField(db_index=True)
    anomaly_type = models.CharField(max_length=40, choices=TYPE_CHOICES, db_index=True)
    severity = models.CharField(max_length=15, choices=SEVERITY_CHOICES, default="MEDIUM")
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default="OPEN", db_index=True)
    description = models.TextField()
    employee_explanation = models.TextField(blank=True, default="")
    hr_resolution_notes = models.TextField(blank=True, default="")
    resolved_by = models.ForeignKey(
        "core.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="resolved_anomalies",
    )
    resolved_at = models.DateTimeField(null=True, blank=True)
    detected_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "attendance_anomalies"
        ordering = ["-anomaly_date", "-id"]
        indexes = [
            models.Index(fields=["anomaly_type", "status"]),
            models.Index(fields=["employee", "status"]),
        ]


class AttendanceReview(models.Model):
    daily_summary = models.ForeignKey(
        AttendanceDailySummary,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="reviews",
    )
    anomaly = models.ForeignKey(
        AttendanceAnomaly,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviews",
    )
    reviewer = models.ForeignKey(
        "core.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="conducted_attendance_reviews",
    )
    action_taken = models.CharField(max_length=60)
    previous_status = models.CharField(max_length=40, blank=True, default="")
    new_status = models.CharField(max_length=40, blank=True, default="")
    remarks = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "attendance_reviews"
        ordering = ["-created_at"]
