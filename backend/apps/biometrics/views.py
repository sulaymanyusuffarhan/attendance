"""
ZKTeco PDF Report Upload, Inspection, Reprocessing, and Approval API views.
"""
import logging

from django.core.files.base import ContentFile
from django.utils import timezone
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from apps.core.permissions import (
    ActiveChangedPasswordPermission,
    assert_has_permission,
    filter_employees_by_scope,
    make_permission_class,
)
from apps.core.services import record_audit
from apps.organization.models import Employee

from .models import (
    ExtractedAttendanceRecord,
    RawPunchTransaction,
    ReportProcessingJob,
    UploadedReport,
)
from .parser import MaliciousOrInvalidPDFError, validate_pdf_bytes
from .serializers import (
    ExtractedAttendanceRecordSerializer,
    RawPunchTransactionSerializer,
    ReportProcessingJobSerializer,
    UploadedReportSerializer,
)
from .services import backfill_missing_employees_for_report, execute_report_processing
from .tasks import process_uploaded_report_task

logger = logging.getLogger(__name__)


def _dispatch_report_processing(report_id: int, actor_id: int) -> None:
    """
    Dispatch report extraction to Celery worker when available; if the message broker
    is temporarily unreachable or misconfigured, fall back synchronously so offline
    PDF report uploads never fail with HTTP 500.
    """
    try:
        process_uploaded_report_task.delay(report_id, actor_id)
    except Exception as exc:
        logger.warning(
            "Celery broker dispatch failed for report %s (%s); executing synchronously.",
            report_id,
            exc,
        )
        execute_report_processing(report_id=report_id, triggered_by_id=actor_id)


class UploadedReportViewSet(mixins.DestroyModelMixin, viewsets.ReadOnlyModelViewSet):
    queryset = UploadedReport.objects.select_related("uploaded_by", "approved_by").prefetch_related("processing_jobs")
    serializer_class = UploadedReportSerializer
    permission_classes = [
        make_permission_class(
            "biometrics.upload_report",
            "biometrics.manage_imports",
            "hr.review_attendance",
            "system.configure",
        )
    ]
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    filterset_fields = ["status", "report_type"]

    def perform_destroy(self, instance: UploadedReport):
        assert_has_permission(
            self.request.user,
            ["biometrics.manage_imports", "hr.manage_employees", "system.configure"],
        )
        from apps.operations.models import AttendanceAnomaly, AttendanceDailySummary

        filename = instance.original_filename
        rep_id = instance.id
        AttendanceDailySummary.objects.filter(source_report=instance).delete()
        AttendanceAnomaly.objects.filter(source_report=instance).delete()
        instance.delete()
        record_audit(
            actor=self.request.user,
            action="REPORT_DELETED",
            module="BIOMETRICS",
            target_type="UploadedReport",
            target_id=rep_id,
            request=self.request,
            after_state={"filename": filename},
        )

    @action(detail=False, methods=["post"], url_path="upload")
    def upload_pdf(self, request):
        assert_has_permission(
            request.user,
            ["biometrics.upload_report", "org.manage_official_structure", "system.configure"],
        )
        upload = request.FILES.get("file")
        if not upload:
            return Response({"detail": "PDF file is required under field 'file'."}, status=400)
        if not upload.name.lower().endswith(".pdf"):
            return Response({"detail": "Only ZKTeco .pdf reports are accepted."}, status=400)

        raw_bytes = upload.read()
        try:
            sha256_hash = validate_pdf_bytes(raw_bytes)
        except MaliciousOrInvalidPDFError as exc:
            record_audit(
                actor=request.user,
                action="REPORT_UPLOAD_REJECTED_SECURITY",
                module="BIOMETRICS",
                request=request,
                remarks=str(exc),
                after_state={"filename": upload.name},
            )
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        force_reprocess = str(request.data.get("force_reprocess", "")).lower() in {"1", "true", "yes"}
        import_missing_only = str(request.data.get("import_missing_only", "")).lower() in {"1", "true", "yes"}
        raw_pref_office = request.data.get("default_office_id")
        pref_office_id = int(raw_pref_office) if raw_pref_office and str(raw_pref_office).isdigit() else None

        existing = UploadedReport.objects.filter(sha256_hash=sha256_hash).first()
        if existing:
            has_unlinked_rows = ExtractedAttendanceRecord.objects.filter(
                report=existing,
                matched_employee__isnull=True,
            ).exists()

            if (has_unlinked_rows or import_missing_only) and not force_reprocess and existing.status not in {"FAILED", "QUEUED"}:
                backfill_res = backfill_missing_employees_for_report(
                    report_id=existing.id,
                    triggered_by_id=request.user.id,
                    default_office_id=pref_office_id,
                )
                existing.refresh_from_db()
                record_audit(
                    actor=request.user,
                    action="REPORT_BACKFILLED_MISSING_EMPLOYEES",
                    module="BIOMETRICS",
                    target_type="UploadedReport",
                    target_id=existing.id,
                    request=request,
                    after_state=backfill_res,
                )
                payload = UploadedReportSerializer(existing).data
                payload["backfill_result"] = backfill_res
                return Response(payload, status=status.HTTP_200_OK)

            if existing.status in {"FAILED", "QUEUED"} or force_reprocess:
                safe_name = upload.name.replace("..", "").replace("/", "_").replace("\\", "_")
                if not existing.file or not existing.file.storage.exists(existing.file.name):
                    existing.file.save(safe_name, ContentFile(raw_bytes), save=False)
                if pref_office_id:
                    s = dict(existing.summary or {})
                    s["preferred_office_id"] = pref_office_id
                    existing.summary = s
                existing.status = "QUEUED"
                existing.save(update_fields=["file", "status", "summary", "updated_at"])
                _dispatch_report_processing(existing.id, request.user.id)
                existing.refresh_from_db()
                record_audit(
                    actor=request.user,
                    action="REPORT_REPROCESSED_ON_REUPLOAD",
                    module="BIOMETRICS",
                    target_type="UploadedReport",
                    target_id=existing.id,
                    request=request,
                    after_state={"filename": existing.original_filename, "sha256": sha256_hash},
                )
                return Response(UploadedReportSerializer(existing).data, status=status.HTTP_200_OK)

            return Response(
                {
                    "detail": (
                        f"Duplicate report prevented: an identical PDF ('{existing.original_filename}', "
                        f"uploaded {existing.created_at.strftime('%Y-%m-%d %H:%M')}) already exists with status {existing.status} "
                        "and all extracted employees are already imported. Click Reprocess if you want a full re-reconciliation."
                    ),
                    "existing_report_id": existing.id,
                    "sha256_hash": sha256_hash,
                },
                status=status.HTTP_409_CONFLICT,
            )

        safe_name = upload.name.replace("..", "").replace("/", "_").replace("\\", "_")
        initial_summary = {"preferred_office_id": pref_office_id} if pref_office_id else {}
        report = UploadedReport.objects.create(
            original_filename=safe_name,
            file_size_bytes=len(raw_bytes),
            sha256_hash=sha256_hash,
            source_system=request.data.get("source_system") or "ZKTime Web 2.0.4.14958",
            report_type=request.data.get("report_type") or "FIRST_IN_LAST_OUT",
            status="QUEUED",
            summary=initial_summary,
            uploaded_by=request.user,
        )
        report.file.save(safe_name, ContentFile(raw_bytes), save=True)

        record_audit(
            actor=request.user,
            action="REPORT_UPLOADED",
            module="BIOMETRICS",
            target_type="UploadedReport",
            target_id=report.id,
            request=request,
            after_state={"filename": safe_name, "sha256": sha256_hash, "bytes": len(raw_bytes)},
        )

        # Trigger Celery task (executes eagerly in local/test when CELERY_TASK_ALWAYS_EAGER=True,
        # asynchronously on Celery Redis worker in Docker production, or synchronously if broker fails).
        _dispatch_report_processing(report.id, request.user.id)
        report.refresh_from_db()
        return Response(UploadedReportSerializer(report).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="reprocess")
    def reprocess(self, request, pk=None):
        assert_has_permission(
            request.user,
            [
                "biometrics.manage_imports",
                "biometrics.upload_report",
                "org.manage_official_structure",
                "hr.review_attendance",
                "system.configure",
            ],
        )
        report: UploadedReport = self.get_object()
        report.status = "QUEUED"
        report.save(update_fields=["status", "updated_at"])
        _dispatch_report_processing(report.id, request.user.id)
        report.refresh_from_db()
        record_audit(
            actor=request.user,
            action="REPORT_REPROCESSED",
            module="BIOMETRICS",
            target_type="UploadedReport",
            target_id=report.id,
            request=request,
        )
        return Response(UploadedReportSerializer(report).data)

    @action(detail=True, methods=["post"], url_path="backfill-missing")
    def backfill_missing(self, request, pk=None):
        """
        Import ONLY missing employees (e.g. Personnel IDs whose sample employee profiles
        were deleted) from this report without touching or duplicating existing employees.
        """
        assert_has_permission(
            request.user,
            [
                "biometrics.manage_imports",
                "biometrics.upload_report",
                "org.manage_official_structure",
                "hr.manage_employees",
                "system.configure",
            ],
        )
        report: UploadedReport = self.get_object()
        raw_pref_office = request.data.get("default_office_id")
        pref_office_id = int(raw_pref_office) if raw_pref_office and str(raw_pref_office).isdigit() else None
        res = backfill_missing_employees_for_report(
            report_id=report.id,
            triggered_by_id=request.user.id,
            default_office_id=pref_office_id,
        )
        report.refresh_from_db()
        record_audit(
            actor=request.user,
            action="REPORT_BACKFILLED_MISSING_EMPLOYEES",
            module="BIOMETRICS",
            target_type="UploadedReport",
            target_id=report.id,
            request=request,
            after_state=res,
        )
        payload = UploadedReportSerializer(report).data
        payload["backfill_result"] = res
        return Response(payload)

    @action(detail=True, methods=["post"], url_path="approve-for-hr")
    def approve_for_hr(self, request, pk=None):
        assert_has_permission(request.user, ["biometrics.manage_imports", "hr.review_attendance"])
        report: UploadedReport = self.get_object()
        if report.status == "FAILED":
            return Response({"detail": "Failed reports cannot be approved for HR analysis."}, status=400)
        report.status = "APPROVED_FOR_HR"
        report.approved_by = request.user
        report.approved_at = timezone.now()
        report.save(update_fields=["status", "approved_by", "approved_at", "updated_at"])
        record_audit(
            actor=request.user,
            action="REPORT_APPROVED_FOR_HR",
            module="BIOMETRICS",
            target_type="UploadedReport",
            target_id=report.id,
            request=request,
        )
        return Response(UploadedReportSerializer(report).data)

    @action(detail=True, methods=["get"], url_path="jobs")
    def list_jobs(self, request, pk=None):
        report: UploadedReport = self.get_object()
        return Response(ReportProcessingJobSerializer(report.processing_jobs.all(), many=True).data)

    @action(
        detail=False,
        methods=["get"],
        url_path="periods",
        permission_classes=[ActiveChangedPasswordPermission],
    )
    def list_periods(self, request):
        """
        Returns available reporting periods from processed biometric uploads so Dashboard,
        Analytics, Employee Profile, and Institutional Reports automatically default to
        the latest uploaded ZKTeco report period.
        """
        reps = (
            UploadedReport.objects.filter(reporting_period_start__isnull=False)
            .exclude(status__in=["FAILED", "QUEUED", "PROCESSING"])
            .order_by("-created_at")[:25]
        )
        periods = []
        seen: set[tuple[int, int]] = set()
        for r in reps:
            dt = r.reporting_period_start
            key = (dt.year, dt.month)
            if key in seen:
                continue
            seen.add(key)
            periods.append(
                {
                    "report_id": r.id,
                    "year": dt.year,
                    "month": dt.month,
                    "period_start": str(r.reporting_period_start),
                    "period_end": str(r.reporting_period_end or r.reporting_period_start),
                    "filename": r.original_filename,
                    "rows_extracted": (r.summary or {}).get("rows_extracted", 0),
                }
            )
        return Response({"periods": periods, "latest": periods[0] if periods else None})

    @action(detail=False, methods=["get"], url_path="sample-pdf")
    def download_sample_pdf(self, request):
        from datetime import date
        from django.http import HttpResponse
        from samples.generate_sample_zkteco_pdf import build_sample_zkteco_pdf_bytes

        start_str = request.query_params.get("start_date", "2026-11-16")
        end_str = request.query_params.get("end_date", "2026-11-27")
        try:
            d1 = date.fromisoformat(start_str)
            d2 = date.fromisoformat(end_str)
        except ValueError:
            d1, d2 = date(2026, 11, 16), date(2026, 11, 27)
        pdf_bytes = build_sample_zkteco_pdf_bytes(d1, d2)
        resp = HttpResponse(pdf_bytes, content_type="application/pdf")
        resp["Content-Disposition"] = f'attachment; filename="zkteco_sample_{d1}_{d2}.pdf"'
        return resp


class ExtractedAttendanceRecordViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = ExtractedAttendanceRecordSerializer
    permission_classes = [ActiveChangedPasswordPermission]
    filterset_fields = [
        "report",
        "personnel_no",
        "attendance_date",
        "matched_employee",
        "resolved_unit",
        "resolved_office",
        "office_ambiguous",
        "is_duplicate",
    ]
    search_fields = [
        "personnel_no",
        "source_department",
        "source_first_name",
        "matched_employee__full_name",
    ]

    def get_queryset(self):
        user_perms = self.request.user.permission_codes()
        qs = ExtractedAttendanceRecord.objects.select_related(
            "matched_employee", "resolved_unit", "resolved_office"
        ).order_by("attendance_date", "personnel_no", "id")
        if (
            "biometrics.manage_imports" in user_perms
            or "hr.review_attendance" in user_perms
            or "system.configure" in user_perms
            or self.request.user.is_superuser
        ):
            return qs
        emp_ids = filter_employees_by_scope(Employee.objects.all(), self.request.user).values_list("id", flat=True)
        return qs.filter(matched_employee_id__in=emp_ids)


class RawPunchTransactionViewSet(viewsets.ModelViewSet):
    queryset = RawPunchTransaction.objects.select_related("employee", "office").all()
    serializer_class = RawPunchTransactionSerializer
    permission_classes = [make_permission_class("biometrics.manage_imports", "system.configure")]
    filterset_fields = ["personnel_no", "employee", "device_id", "office", "transaction_type"]
