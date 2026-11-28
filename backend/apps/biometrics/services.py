"""
Report Ingestion, Personnel Matching, Department Reconciliation, and Office Identification Service.
"""
from typing import Optional

from django.db import models, transaction
from django.utils import timezone

from apps.core.models import Office, Role, User
from apps.core.services import notify_roles, notify_users
from apps.organization.models import DepartmentAlias, Employee, EmployeeAssignment

from .models import ExtractedAttendanceRecord, ReportProcessingJob, UploadedReport
from .parser import parse_zkteco_pdf_bytes


def _build_employee_lookup() -> tuple[dict[str, Employee], dict[str, list[Employee]]]:
    exact_map: dict[str, Employee] = {}
    stripped_map: dict[str, list[Employee]] = {}
    for emp in Employee.objects.select_related("office", "primary_unit").all():
        exact_map[emp.personnel_no] = emp
        norm_num = emp.personnel_no.lstrip("0") or "0"
        stripped_map.setdefault(norm_num, []).append(emp)
    return exact_map, stripped_map


def _resolve_employee_office_on_date(emp: Employee, target_date) -> Optional[Office]:
    hist = (
        EmployeeAssignment.objects.filter(employee=emp, effective_from__lte=target_date)
        .filter(models.Q(effective_to__isnull=True) | models.Q(effective_to__gte=target_date))
        .select_related("office")
        .order_by("-effective_from", "-id")
        .first()
    )
    return hist.office if hist else emp.office


def execute_report_processing(report_id: int, triggered_by_id: Optional[int] = None) -> ReportProcessingJob:
    report = UploadedReport.objects.get(pk=report_id)
    actor = User.objects.filter(pk=triggered_by_id).first() if triggered_by_id else report.uploaded_by

    job = ReportProcessingJob.objects.create(
        report=report,
        status="RUNNING",
        triggered_by=actor,
        started_at=timezone.now(),
    )
    report.status = "PROCESSING"
    report.save(update_fields=["status", "updated_at"])

    try:
        report.file.open("rb")
        pdf_bytes = report.file.read()
        report.file.close()

        parsed = parse_zkteco_pdf_bytes(pdf_bytes)

        if not parsed.rows:
            preview_hint = (
                f" Detected page text preview: {' | '.join(parsed.diagnostic_preview[:4])}"
                if parsed.diagnostic_preview
                else " No readable text or OCR tokens were detected on any page."
            )
            job.status = "FAILED"
            job.extraction_method = parsed.extraction_method
            job.pages_processed = parsed.page_count
            job.error_message = (
                "No ZKTeco attendance rows could be extracted from the PDF." + preview_hint
            )
            job.issues = parsed.warnings
            job.completed_at = timezone.now()
            job.save()
            report.status = "FAILED"
            report.summary = {
                "error": job.error_message,
                "warnings": parsed.warnings,
                "diagnostic_preview": parsed.diagnostic_preview,
            }
            report.save(update_fields=["status", "summary", "updated_at"])
            if actor:
                notify_users(
                    [actor],
                    title=f"Report Processing Failed: {report.original_filename}",
                    message=job.error_message,
                    category="REPORT_PROCESSING",
                    link_path="/uploads",
                )
            return job

        exact_emp_map, stripped_emp_map = _build_employee_lookup()
        device_office_map: dict[str, Office] = {}
        for off in Office.objects.filter(is_active=True):
            for dev_id in off.device_identifiers or []:
                device_office_map[str(dev_id).strip().upper()] = off

        alias_cache: dict[str, DepartmentAlias] = {
            a.source_label: a
            for a in DepartmentAlias.objects.select_related("organizational_unit", "default_office").all()
        }

        unmapped_personnel: set[str] = set()
        unmapped_departments: set[str] = set()
        matched_emp_ids: set[int] = set()
        ambiguous_office_count = 0
        duplicate_rows_count = 0
        issues: list[dict] = list(parsed.warnings)

        with transaction.atomic():
            # Clean previous extracted rows and report-linked anomalies on reprocess
            ExtractedAttendanceRecord.objects.filter(report=report).delete()
            from apps.operations.models import AttendanceAnomaly

            AttendanceAnomaly.objects.filter(source_report=report).delete()

            records_to_create: list[ExtractedAttendanceRecord] = []
            report_level_anomalies: list[AttendanceAnomaly] = []

            for row in parsed.rows:
                pno = str(row["personnel_no"]).strip()
                emp = exact_emp_map.get(pno)
                if emp is None and pno.isdigit():
                    candidates = stripped_emp_map.get(pno.lstrip("0") or "0", [])
                    if len(candidates) == 1:
                        emp = candidates[0]

                if emp is not None:
                    matched_emp_ids.add(emp.id)
                else:
                    unmapped_personnel.add(pno)

                src_dept = " ".join((row.get("source_department") or "").strip().upper().split())
                resolved_unit = None
                alias_obj = None
                if src_dept:
                    alias_obj = alias_cache.get(src_dept)
                    if alias_obj is None:
                        alias_obj = DepartmentAlias.objects.create(
                            source_label=src_dept,
                            status="UNMAPPED",
                            notes=f"Auto-discovered unmapped ZKTeco label from {report.original_filename}.",
                        )
                        alias_cache[src_dept] = alias_obj
                    if alias_obj.status in {"CONFIRMED", "PROPOSED"} and alias_obj.organizational_unit_id:
                        resolved_unit = alias_obj.organizational_unit
                        if alias_obj.status == "PROPOSED":
                            issues.append(
                                {
                                    "code": "PROPOSED_DEPARTMENT_ALIAS",
                                    "department": src_dept,
                                    "message": f"Department '{src_dept}' uses a PROPOSED mapping awaiting HR confirmation.",
                                }
                            )
                    else:
                        unmapped_departments.add(src_dept)
                elif emp is not None:
                    resolved_unit = emp.primary_unit

                # Office identification without guessing
                dev_key = (row.get("source_device_id") or "").strip().upper()
                device_office = device_office_map.get(dev_key) if dev_key else None
                emp_office = _resolve_employee_office_on_date(emp, row["attendance_date"]) if emp else None
                alias_office = alias_obj.default_office if (alias_obj and alias_obj.default_office_id) else None

                office_ambiguous = False
                resolved_office = None
                if device_office and emp_office:
                    if device_office.id != emp_office.id:
                        # Employee assigned to one office scanned at another office or ambiguous cross-office punch
                        resolved_office = emp_office
                        office_ambiguous = True
                    else:
                        resolved_office = emp_office
                elif emp_office:
                    resolved_office = emp_office
                elif device_office:
                    resolved_office = device_office
                elif alias_office and alias_obj and alias_obj.status == "CONFIRMED":
                    resolved_office = alias_office
                else:
                    office_ambiguous = True

                if office_ambiguous:
                    ambiguous_office_count += 1

                is_dup = bool(row.get("is_duplicate", False))
                if is_dup:
                    duplicate_rows_count += 1

                cin = row.get("first_check_in")
                cout = row.get("last_check_out")
                has_inconsistency = False
                if cin and cout and cout < cin:
                    # Only valid if employee is on an overnight shift; flagged for engine verification
                    has_inconsistency = True

                records_to_create.append(
                    ExtractedAttendanceRecord(
                        report=report,
                        job=job,
                        page_number=int(row.get("page_number", 1)),
                        row_number=int(row.get("row_number", 1)),
                        source_department=src_dept,
                        personnel_no=pno,
                        source_first_name=row.get("source_first_name") or "",
                        attendance_date=row["attendance_date"],
                        first_check_in=cin,
                        last_check_out=cout,
                        source_device_id=dev_key,
                        matched_employee=emp,
                        resolved_unit=resolved_unit or (emp.primary_unit if emp else None),
                        resolved_office=resolved_office,
                        office_ambiguous=office_ambiguous,
                        is_duplicate=is_dup,
                        has_inconsistency=has_inconsistency,
                        raw_row_payload={
                            "raw_cin": row.get("raw_cin", ""),
                            "raw_cout": row.get("raw_cout", ""),
                            "source_first_name": row.get("source_first_name", ""),
                        },
                    )
                )

                if emp is None:
                    report_level_anomalies.append(
                        AttendanceAnomaly(
                            employee=None,
                            source_report=report,
                            personnel_no=pno,
                            anomaly_date=row["attendance_date"],
                            anomaly_type="UNMAPPED_EMPLOYEE",
                            severity="HIGH",
                            status="OPEN",
                            description=(
                                f"Biometric record for Personnel No. '{pno}' (Dept: '{src_dept or 'N/A'}') "
                                f"on {row['attendance_date']} has no matching TBC employee profile."
                            ),
                        )
                    )
                if is_dup:
                    report_level_anomalies.append(
                        AttendanceAnomaly(
                            employee=emp,
                            source_report=report,
                            personnel_no=pno,
                            anomaly_date=row["attendance_date"],
                            anomaly_type="DUPLICATE_RECORD",
                            severity="MEDIUM",
                            status="OPEN",
                            description=f"Duplicate First-In-Last-Out row detected for Personnel No. {pno} on {row['attendance_date']}.",
                        )
                    )
                if office_ambiguous:
                    report_level_anomalies.append(
                        AttendanceAnomaly(
                            employee=emp,
                            source_report=report,
                            personnel_no=pno,
                            anomaly_date=row["attendance_date"],
                            anomaly_type="AMBIGUOUS_OFFICE",
                            severity="MEDIUM",
                            status="OPEN",
                            description=(
                                f"Office identification ambiguous for Personnel No. {pno} on {row['attendance_date']} — "
                                "flagged for IT/HR verification rather than guessing."
                            ),
                        )
                    )

            for unknown_dept in sorted(unmapped_departments):
                report_level_anomalies.append(
                    AttendanceAnomaly(
                        employee=None,
                        source_report=report,
                        personnel_no="",
                        anomaly_date=parsed.period_start or timezone.localdate(),
                        anomaly_type="UNKNOWN_DEPARTMENT",
                        severity="MEDIUM",
                        status="OPEN",
                        description=(
                            f"ZKTeco department label '{unknown_dept}' is not mapped to any official TBC organizational unit."
                        ),
                    )
                )

            for m_date_str in parsed.missing_dates:
                from datetime import date as dt_date

                report_level_anomalies.append(
                    AttendanceAnomaly(
                        employee=None,
                        source_report=report,
                        personnel_no="",
                        anomaly_date=dt_date.fromisoformat(m_date_str),
                        anomaly_type="MISSING_REPORTING_DATE",
                        severity="LOW",
                        status="OPEN",
                        description=f"No biometric rows found for weekday {m_date_str} within reporting period.",
                    )
                )

            ExtractedAttendanceRecord.objects.bulk_create(records_to_create, batch_size=500)
            if report_level_anomalies:
                AttendanceAnomaly.objects.bulk_create(report_level_anomalies, batch_size=500)

            report.reporting_period_start = parsed.period_start
            report.reporting_period_end = parsed.period_end

            # Run deterministic attendance calculation across the reporting period
            from apps.operations.engine import recalculate_attendance_for_period

            calc_summary = recalculate_attendance_for_period(
                start_date=parsed.period_start,
                end_date=parsed.period_end,
                source_report=report,
            )

            total_anomalies = AttendanceAnomaly.objects.filter(source_report=report).count()
            needs_verification = bool(
                unmapped_personnel
                or unmapped_departments
                or ambiguous_office_count
                or duplicate_rows_count
            )

            job.status = "COMPLETED_WITH_WARNINGS" if needs_verification else "COMPLETED"
            job.extraction_method = parsed.extraction_method
            job.pages_processed = parsed.page_count
            job.rows_extracted = len(records_to_create)
            job.matched_employees_count = len(matched_emp_ids)
            job.unmapped_personnel_count = len(unmapped_personnel)
            job.unmapped_department_count = len(unmapped_departments)
            job.ambiguous_office_count = ambiguous_office_count
            job.duplicate_rows_count = duplicate_rows_count
            job.anomalies_detected_count = total_anomalies
            job.missing_dates = parsed.missing_dates
            job.issues = issues[:200]
            job.completed_at = timezone.now()
            job.save()

            report.status = "REQUIRES_VERIFICATION" if needs_verification else "PROCESSED"
            report.summary = {
                "pages_processed": parsed.page_count,
                "extraction_method": parsed.extraction_method,
                "rows_extracted": len(records_to_create),
                "matched_employees": len(matched_emp_ids),
                "unmapped_personnel": sorted(unmapped_personnel),
                "unmapped_departments": sorted(unmapped_departments),
                "ambiguous_office_rows": ambiguous_office_count,
                "duplicate_rows": duplicate_rows_count,
                "missing_dates": parsed.missing_dates,
                "anomalies_detected": total_anomalies,
                "calculation_summary": calc_summary,
            }
            report.save()

        notify_roles(
            [Role.IT_ADMIN, Role.HR_ADMIN, Role.HR_OFFICER],
            title=f"ZKTeco Report Processed: {report.original_filename}",
            message=(
                f"Extracted {job.rows_extracted} rows ({report.reporting_period_start} to {report.reporting_period_end}). "
                f"Matched {job.matched_employees_count} employees; {job.anomalies_detected_count} anomalies flagged."
            ),
            category="REPORT_PROCESSING",
            link_path="/uploads",
        )
        return job

    except Exception as exc:
        job.status = "FAILED"
        job.error_message = str(exc)
        job.completed_at = timezone.now()
        job.save()
        report.status = "FAILED"
        report.summary = {"error": str(exc)}
        report.save(update_fields=["status", "summary", "updated_at"])
        if actor:
            notify_users(
                [actor],
                title=f"Report Processing Error: {report.original_filename}",
                message=f"Processing failed: {exc}",
                category="REPORT_PROCESSING",
                link_path="/uploads",
            )
        raise
