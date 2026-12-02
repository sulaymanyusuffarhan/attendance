"""
Report Ingestion, Auto-Provisioning of New Biometric Personnel, Department Reconciliation,
and Office Identification Service.
"""
from datetime import date
from typing import Optional

from django.contrib.auth.hashers import make_password
from django.db import models, transaction
from django.utils import timezone

from apps.core.models import (
    Office,
    Role,
    User,
    UserRole,
    generate_temporary_password,
    generate_unique_username,
)
from apps.core.services import notify_roles, notify_users
from apps.organization.models import (
    DepartmentAlias,
    Employee,
    EmployeeAssignment,
    OrganizationalUnit,
)
from apps.organization.services import resolve_unit_lineage
from apps.schedules.models import ScheduleAssignment, WorkSchedule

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


def _parse_biometric_name(raw_name: str, personnel_no: str) -> tuple[str, str, str]:
    """
    Splits ZKTeco name text into (first_name, middle_name, surname) cleanly,
    handling full names, single names, blank names, and numeric ZKTeco first names (e.g. '15').
    """
    cleaned = " ".join((raw_name or "").strip().split())
    if not cleaned:
        return "Staff", "", f"PNO-{personnel_no}"

    parts = cleaned.split(" ")
    has_alpha = any(any(ch.isalpha() for ch in p) for p in parts)
    if not has_alpha:
        # Numeric ZKTeco first name (e.g. '15')
        return f"Staff-{cleaned}", "", f"PNO-{personnel_no}"

    if len(parts) == 1:
        return parts[0][:80], "", f"PNO-{personnel_no}"[:80]
    if len(parts) == 2:
        return parts[0][:80], "", parts[1][:80]
    return parts[0][:80], " ".join(parts[1:-1])[:80], parts[-1][:80]


def _get_or_create_holding_unit() -> OrganizationalUnit:
    unit = OrganizationalUnit.objects.filter(code="UNIT-ZK-IMPORTED").first()
    if unit:
        return unit
    hq = (
        OrganizationalUnit.objects.filter(parent__isnull=True).first()
        or OrganizationalUnit.objects.order_by("id").first()
    )
    return OrganizationalUnit.objects.create(
        code="UNIT-ZK-IMPORTED",
        name="Imported Biometric Staff (Pending Unit Mapping)",
        unit_type="SUBSECTION",
        parent=hq,
        is_official_organogram=False,
        is_archived=False,
        description=(
            "Operational holding unit for TBC employees automatically created during ZKTeco "
            "biometric report import whose ZKTeco department label has not yet been mapped."
        ),
    )


def _auto_provision_missing_employees(
    *,
    missing_specs: dict[str, dict],
    alias_cache: dict[str, DepartmentAlias],
    device_office_map: dict[str, Office],
    default_office: Office,
    tazara_office: Optional[Office],
    mikocheni_office: Optional[Office],
    effective_start: date,
    actor: Optional[User],
) -> tuple[list[Employee], list[str]]:
    if not missing_specs:
        return [], []

    unit_by_code_or_name: dict[str, OrganizationalUnit] = {}
    for u in OrganizationalUnit.objects.filter(is_archived=False):
        unit_by_code_or_name[u.code.strip().upper()] = u
        unit_by_code_or_name[u.name.strip().upper()] = u

    holding_unit: Optional[OrganizationalUnit] = None
    default_schedule = (
        WorkSchedule.objects.filter(code="SCHED_D", is_active=True).first()
        or WorkSchedule.objects.filter(is_active=True).order_by("id").first()
    )
    emp_role = Role.objects.filter(code=Role.EMPLOYEE).first()

    existing_usernames: set[str] = {
        u.lower() for u in User.objects.values_list("username", flat=True)
    }
    # Pre-compute password hash once for fast bulk onboarding of hundreds of biometric personnel
    shared_bootstrap_hash = make_password(generate_temporary_password())

    created_employees: list[Employee] = []
    created_pnos: list[str] = []
    user_roles_to_create: list[UserRole] = []
    emp_assignments_to_create: list[EmployeeAssignment] = []
    sched_assignments_to_create: list[ScheduleAssignment] = []

    for pno, spec in missing_specs.items():
        src_dept = spec["source_department"]
        dev_key = spec["source_device_id"]
        raw_name = spec["source_first_name"]

        # Resolve target OrganizationalUnit
        alias_obj = alias_cache.get(src_dept) if src_dept else None
        target_unit: Optional[OrganizationalUnit] = None
        if alias_obj and alias_obj.status in {"CONFIRMED", "PROPOSED"} and alias_obj.organizational_unit_id:
            target_unit = alias_obj.organizational_unit
        elif src_dept and src_dept in unit_by_code_or_name:
            target_unit = unit_by_code_or_name[src_dept]
        else:
            if holding_unit is None:
                holding_unit = _get_or_create_holding_unit()
            target_unit = holding_unit

        # Resolve target Office
        if dev_key and dev_key in device_office_map:
            target_office = device_office_map[dev_key]
        elif alias_obj and alias_obj.default_office_id:
            target_office = alias_obj.default_office
        elif tazara_office and ("TAZARA" in src_dept or "TAZARA" in dev_key):
            target_office = tazara_office
        elif mikocheni_office and ("MIKOCHENI" in src_dept or "MIKOCHENI" in dev_key):
            target_office = mikocheni_office
        else:
            target_office = default_office

        first_name, middle_name, surname = _parse_biometric_name(raw_name, pno)
        full_name = " ".join(p for p in [first_name, middle_name, surname] if p)

        uname = generate_unique_username(
            first_name,
            surname,
            existing_checker=lambda candidate: candidate.lower() in existing_usernames,
        )
        existing_usernames.add(uname.lower())

        user = User(
            username=uname,
            password=shared_bootstrap_hash,
            email="",
            full_name=full_name,
            is_active=True,
            must_change_password=True,
        )
        user.save()

        if emp_role:
            user_roles_to_create.append(
                UserRole(user=user, role=emp_role, is_active=True, assigned_by=actor)
            )

        directorate, section, subsection = resolve_unit_lineage(target_unit)
        emp = Employee.objects.create(
            personnel_no=pno,
            user=user,
            first_name=first_name,
            middle_name=middle_name,
            surname=surname,
            full_name=full_name,
            office=target_office,
            primary_unit=target_unit,
            directorate=directorate,
            section=section,
            subsection=subsection,
            job_title="Staff Member (Imported from Biometric Report)",
            employment_status="ACTIVE",
            default_schedule=default_schedule,
            assignment_effective_date=effective_start,
        )
        created_employees.append(emp)
        created_pnos.append(pno)

        emp_assignments_to_create.append(
            EmployeeAssignment(
                employee=emp,
                office=target_office,
                organizational_unit=target_unit,
                job_title=emp.job_title,
                effective_from=effective_start,
                is_primary=True,
                change_reason=f"Auto-provisioned from ZKTeco biometric report import (Dept: {src_dept or 'N/A'}).",
                recorded_by=actor,
            )
        )
        if default_schedule:
            sched_assignments_to_create.append(
                ScheduleAssignment(
                    employee=emp,
                    schedule=default_schedule,
                    effective_from=effective_start,
                    reason="Default schedule assigned during ZKTeco biometric profile import.",
                    assigned_by=actor,
                )
            )

    if user_roles_to_create:
        UserRole.objects.bulk_create(user_roles_to_create, ignore_conflicts=True, batch_size=500)
    if emp_assignments_to_create:
        EmployeeAssignment.objects.bulk_create(emp_assignments_to_create, batch_size=500)
    if sched_assignments_to_create:
        ScheduleAssignment.objects.bulk_create(sched_assignments_to_create, batch_size=500)

    return created_employees, created_pnos


def execute_report_processing(
    report_id: int,
    triggered_by_id: Optional[int] = None,
    auto_create_employees: bool = True,
) -> ReportProcessingJob:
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

        active_offices = list(Office.objects.filter(is_active=True).order_by("id"))
        device_office_map: dict[str, Office] = {}
        mikocheni_office: Optional[Office] = None
        tazara_office: Optional[Office] = None
        for off in active_offices:
            if "MIKOCHENI" in off.code.upper() or "MIKOCHENI" in off.name.upper():
                mikocheni_office = off
            if "TAZARA" in off.code.upper() or "TAZARA" in off.name.upper():
                tazara_office = off
            for dev_id in off.device_identifiers or []:
                device_office_map[str(dev_id).strip().upper()] = off
        preferred_office_id = (report.summary or {}).get("preferred_office_id")
        preferred_office = (
            next((o for o in active_offices if o.id == int(preferred_office_id)), None)
            if preferred_office_id and str(preferred_office_id).isdigit()
            else None
        )
        default_office = (
            preferred_office
            or mikocheni_office
            or (active_offices[0] if active_offices else Office.objects.first())
        )

        alias_cache: dict[str, DepartmentAlias] = {
            a.source_label: a
            for a in DepartmentAlias.objects.select_related("organizational_unit", "default_office").all()
        }

        unmapped_personnel: set[str] = set()
        unmapped_departments: set[str] = set()
        matched_emp_ids: set[int] = set()
        auto_created_pnos: list[str] = []
        ambiguous_office_count = 0
        duplicate_rows_count = 0
        issues: list[dict] = list(parsed.warnings)

        with transaction.atomic():
            exact_emp_map, stripped_emp_map = _build_employee_lookup()

            # Register any newly discovered ZKTeco department labels first
            for row in parsed.rows:
                src_dept = " ".join((row.get("source_department") or "").strip().upper().split())
                if src_dept and src_dept not in alias_cache:
                    alias_cache[src_dept] = DepartmentAlias.objects.create(
                        source_label=src_dept,
                        status="UNMAPPED",
                        notes=f"Auto-discovered unmapped ZKTeco label from {report.original_filename}.",
                    )

            # Auto-create Employee profiles for any new Personnel No. present in the imported report
            if auto_create_employees and default_office is not None:
                missing_specs: dict[str, dict] = {}
                for row in parsed.rows:
                    pno = str(row["personnel_no"]).strip()
                    if not pno:
                        continue
                    emp = exact_emp_map.get(pno)
                    if emp is None and pno.isdigit():
                        candidates = stripped_emp_map.get(pno.lstrip("0") or "0", [])
                        if len(candidates) == 1:
                            emp = candidates[0]
                    if emp is None and pno not in missing_specs:
                        missing_specs[pno] = {
                            "source_department": " ".join(
                                (row.get("source_department") or "").strip().upper().split()
                            ),
                            "source_first_name": (row.get("source_first_name") or "").strip(),
                            "source_device_id": (row.get("source_device_id") or "").strip().upper(),
                        }
                    elif emp is None and pno in missing_specs:
                        # Enrich name/department if an earlier row had blank fields
                        if not missing_specs[pno]["source_first_name"] and row.get("source_first_name"):
                            missing_specs[pno]["source_first_name"] = str(row["source_first_name"]).strip()
                        if not missing_specs[pno]["source_department"] and row.get("source_department"):
                            missing_specs[pno]["source_department"] = " ".join(
                                str(row["source_department"]).strip().upper().split()
                            )

                if missing_specs:
                    eff_start = min(parsed.period_start or timezone.localdate(), date(2025, 1, 1))
                    new_emps, auto_created_pnos = _auto_provision_missing_employees(
                        missing_specs=missing_specs,
                        alias_cache=alias_cache,
                        device_office_map=device_office_map,
                        default_office=default_office,
                        tazara_office=tazara_office,
                        mikocheni_office=mikocheni_office,
                        effective_start=eff_start,
                        actor=actor,
                    )
                    for ne in new_emps:
                        exact_emp_map[ne.personnel_no] = ne
                        norm_num = ne.personnel_no.lstrip("0") or "0"
                        stripped_emp_map.setdefault(norm_num, []).append(ne)

            # Preload EmployeeAssignment history in memory to avoid per-row SQL queries
            assignments_by_emp: dict[int, list[EmployeeAssignment]] = {}
            for ea in EmployeeAssignment.objects.select_related("office").order_by(
                "-effective_from", "-id"
            ):
                assignments_by_emp.setdefault(ea.employee_id, []).append(ea)

            def _office_on_date(emp_obj: Employee, target_d: date) -> Optional[Office]:
                for ea in assignments_by_emp.get(emp_obj.id, []):
                    if ea.effective_from <= target_d and (
                        ea.effective_to is None or ea.effective_to >= target_d
                    ):
                        return ea.office
                return emp_obj.office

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
                    if alias_obj and alias_obj.status in {"CONFIRMED", "PROPOSED"} and alias_obj.organizational_unit_id:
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

                dev_key = (row.get("source_device_id") or "").strip().upper()
                device_office = device_office_map.get(dev_key) if dev_key else None
                emp_office = _office_on_date(emp, row["attendance_date"]) if emp else None
                alias_office = alias_obj.default_office if (alias_obj and alias_obj.default_office_id) else None

                office_ambiguous = False
                resolved_office = None
                if device_office and emp_office:
                    if device_office.id != emp_office.id:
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
                has_inconsistency = bool(cin and cout and cout < cin)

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
                report_level_anomalies.append(
                    AttendanceAnomaly(
                        employee=None,
                        source_report=report,
                        personnel_no="",
                        anomaly_date=date.fromisoformat(m_date_str),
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

            # Evaluate attendance across all matched & newly auto-created employees for the imported period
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
                "preferred_office_id": preferred_office.id if preferred_office else None,
                "pages_processed": parsed.page_count,
                "extraction_method": parsed.extraction_method,
                "rows_extracted": len(records_to_create),
                "matched_employees": len(matched_emp_ids),
                "auto_created_employees": len(auto_created_pnos),
                "auto_created_personnel": sorted(auto_created_pnos),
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
                f"Matched {job.matched_employees_count} employees ({len(auto_created_pnos)} new profiles auto-created); "
                f"{job.anomalies_detected_count} anomalies flagged."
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


def backfill_missing_employees_for_report(
    report_id: int,
    triggered_by_id: Optional[int] = None,
    default_office_id: Optional[int] = None,
) -> dict:
    """
    Targeted re-import for an already-processed report (e.g., after sample/demo employees
    were deleted): inspects ONLY unlinked ExtractedAttendanceRecord rows (matched_employee IS NULL),
    auto-creates TBC employee profiles ONLY for missing Personnel Nos. without modifying or
    duplicating any already-existing employees or their attendance records, and calculates
    daily attendance summaries solely for the newly backfilled employees.
    """
    from apps.operations.engine import recalculate_attendance_for_period

    report = UploadedReport.objects.get(pk=report_id)
    actor = User.objects.filter(pk=triggered_by_id).first() if triggered_by_id else report.uploaded_by

    unlinked_qs = ExtractedAttendanceRecord.objects.filter(
        report=report,
        matched_employee__isnull=True,
    ).order_by("id")
    unlinked_rows = list(unlinked_qs)
    if not unlinked_rows:
        return {
            "report_id": report.id,
            "newly_created_count": 0,
            "newly_created_personnel": [],
            "relinked_rows": 0,
        }

    active_offices = list(Office.objects.filter(is_active=True).order_by("id"))
    device_office_map: dict[str, Office] = {}
    mikocheni_office: Optional[Office] = None
    tazara_office: Optional[Office] = None
    for off in active_offices:
        if "MIKOCHENI" in off.code.upper() or "MIKOCHENI" in off.name.upper():
            mikocheni_office = off
        if "TAZARA" in off.code.upper() or "TAZARA" in off.name.upper():
            tazara_office = off
        for dev_id in off.device_identifiers or []:
            device_office_map[str(dev_id).strip().upper()] = off

    pref_id = default_office_id or (report.summary or {}).get("preferred_office_id")
    pref_office = (
        next((o for o in active_offices if o.id == int(pref_id)), None)
        if pref_id and str(pref_id).isdigit()
        else None
    )
    default_office = (
        pref_office
        or mikocheni_office
        or (active_offices[0] if active_offices else Office.objects.first())
    )

    alias_cache: dict[str, DepartmentAlias] = {
        a.source_label: a
        for a in DepartmentAlias.objects.select_related("organizational_unit", "default_office").all()
    }

    with transaction.atomic():
        exact_emp_map, stripped_emp_map = _build_employee_lookup()
        missing_specs: dict[str, dict] = {}
        for r in unlinked_rows:
            pno = (r.personnel_no or "").strip()
            if not pno:
                continue
            emp = exact_emp_map.get(pno)
            if emp is None and pno.isdigit():
                cands = stripped_emp_map.get(pno.lstrip("0") or "0", [])
                if len(cands) == 1:
                    emp = cands[0]
            if emp is None and pno not in missing_specs:
                missing_specs[pno] = {
                    "source_department": (r.source_department or "").strip().upper(),
                    "source_first_name": (r.source_first_name or "").strip(),
                    "source_device_id": (r.source_device_id or "").strip().upper(),
                }
            elif emp is None and pno in missing_specs:
                if not missing_specs[pno]["source_first_name"] and r.source_first_name:
                    missing_specs[pno]["source_first_name"] = r.source_first_name.strip()
                if not missing_specs[pno]["source_department"] and r.source_department:
                    missing_specs[pno]["source_department"] = r.source_department.strip().upper()

        created_emps: list[Employee] = []
        created_pnos: list[str] = []
        if missing_specs and default_office is not None:
            eff_start = min(report.reporting_period_start or timezone.localdate(), date(2025, 1, 1))
            created_emps, created_pnos = _auto_provision_missing_employees(
                missing_specs=missing_specs,
                alias_cache=alias_cache,
                device_office_map=device_office_map,
                default_office=default_office,
                tazara_office=tazara_office,
                mikocheni_office=mikocheni_office,
                effective_start=eff_start,
                actor=actor,
            )
            for ne in created_emps:
                exact_emp_map[ne.personnel_no] = ne
                norm_num = ne.personnel_no.lstrip("0") or "0"
                stripped_emp_map.setdefault(norm_num, []).append(ne)

        affected_emps_by_id: dict[int, Employee] = {}
        rows_to_update: list[ExtractedAttendanceRecord] = []
        for r in unlinked_rows:
            pno = (r.personnel_no or "").strip()
            emp = exact_emp_map.get(pno)
            if emp is None and pno.isdigit():
                cands = stripped_emp_map.get(pno.lstrip("0") or "0", [])
                if len(cands) == 1:
                    emp = cands[0]
            if emp is not None:
                r.matched_employee = emp
                if not r.resolved_unit_id:
                    r.resolved_unit = emp.primary_unit
                r.resolved_office = emp.office
                rows_to_update.append(r)
                affected_emps_by_id[emp.id] = emp

        if rows_to_update:
            ExtractedAttendanceRecord.objects.bulk_update(
                rows_to_update,
                ["matched_employee", "resolved_unit", "resolved_office"],
                batch_size=500,
            )

        if affected_emps_by_id and report.reporting_period_start and report.reporting_period_end:
            recalculate_attendance_for_period(
                start_date=report.reporting_period_start,
                end_date=report.reporting_period_end,
                employees=list(affected_emps_by_id.values()),
                source_report=report,
            )

        summary = dict(report.summary or {})
        distinct_matched = (
            ExtractedAttendanceRecord.objects.filter(report=report, matched_employee__isnull=False)
            .values("matched_employee_id")
            .distinct()
            .count()
        )
        summary["matched_employees"] = distinct_matched
        summary["backfilled_employees"] = len(created_pnos)
        summary["backfilled_personnel"] = sorted(created_pnos)
        prev_auto = set(summary.get("auto_created_personnel") or []) | set(created_pnos)
        summary["auto_created_personnel"] = sorted(prev_auto)
        summary["auto_created_employees"] = len(prev_auto)
        report.summary = summary
        report.save(update_fields=["summary", "updated_at"])

    return {
        "report_id": report.id,
        "newly_created_count": len(created_pnos),
        "newly_created_personnel": sorted(created_pnos),
        "relinked_rows": len(rows_to_update),
    }

