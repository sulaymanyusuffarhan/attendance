"""
Organizational Drill-Down Attendance Analytics & 17 Institutional Reports Engine.
"""
from django.db.models import Count, Q
from django.http import HttpResponse
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.biometrics.models import ExtractedAttendanceRecord, UploadedReport
from apps.core.models import Office
from apps.core.permissions import (
    ActiveChangedPasswordPermission,
    assert_has_permission,
    can_access_employee,
    can_manage_unit,
    filter_employees_by_scope,
    get_user_scope,
)
from apps.core.services import record_audit
from apps.operations.models import (
    AttendanceAnomaly,
    AttendanceDailySummary,
    AttendanceExceptionRequest,
    LeaveRecord,
    OfficialDutyAssignment,
)
from apps.organization.models import Employee, OrganizationalUnit
from apps.schedules.models import WeeklyShiftAssignment

from .performance import (
    aggregate_employee_daily_stats,
    compute_performance_metrics,
    employee_descending_sort_key,
    employee_underperforming_sort_key,
    resolve_date_window,
    sum_metric_dicts,
)
from .reports import (
    CLASSIFICATION_LEGEND,
    REPORT_CATALOG,
    render_report_csv,
    render_report_excel,
    render_report_pdf,
)


def _scoped_unit_employee_ids(base_emp_qs, unit_id: int | None, office_id: int | None) -> set[int]:
    qs = base_emp_qs
    if office_id:
        qs = qs.filter(office_id=office_id)
    if unit_id:
        desc_ids = OrganizationalUnit.get_descendant_ids_for_many([unit_id])
        qs = qs.filter(
            Q(primary_unit_id__in=desc_ids)
            | Q(directorate_id__in=desc_ids)
            | Q(section_id__in=desc_ids)
            | Q(subsection_id__in=desc_ids)
        )
    return set(qs.values_list("id", flat=True).distinct())


class AnalyticsOverviewView(APIView):
    """
    Powers Institutional Dashboard, Directorate Analysis, Section Analysis, Team Analysis,
    Two-Office Comparison, and Interactive Stat Drill-Downs.
    """

    permission_classes = [ActiveChangedPasswordPermission]

    def get(self, request):
        user = request.user
        scope = get_user_scope(user)

        available_periods = []
        seen_periods: set[tuple[int, int]] = set()
        for rep in (
            UploadedReport.objects.filter(reporting_period_start__isnull=False)
            .exclude(status__in=["FAILED", "QUEUED", "PROCESSING"])
            .order_by("-created_at")[:25]
        ):
            p_dt = rep.reporting_period_start
            p_key = (p_dt.year, p_dt.month)
            if p_key not in seen_periods:
                seen_periods.add(p_key)
                available_periods.append(
                    {
                        "report_id": rep.id,
                        "year": p_dt.year,
                        "month": p_dt.month,
                        "filename": rep.original_filename,
                        "rows_extracted": (rep.summary or {}).get("rows_extracted", 0),
                    }
                )

        default_year = available_periods[0]["year"] if available_periods else timezone.localdate().year
        default_month = available_periods[0]["month"] if available_periods else timezone.localdate().month

        start_dt, end_dt, year, month, date_range_meta = resolve_date_window(
            request.query_params,
            default_year=default_year,
            default_month=default_month,
        )
        unit_id_raw = request.query_params.get("unit_id")
        office_id_raw = request.query_params.get("office_id")
        schedule_id_raw = request.query_params.get("schedule_id")
        status_filter = request.query_params.get("attendance_status")
        review_filter = request.query_params.get("hr_review_status")
        metric_filter = request.query_params.get("metric")

        unit_id = int(unit_id_raw) if (unit_id_raw and str(unit_id_raw).isdigit()) else None
        office_id = int(office_id_raw) if (office_id_raw and str(office_id_raw).isdigit()) else None
        schedule_id = int(schedule_id_raw) if (schedule_id_raw and str(schedule_id_raw).isdigit()) else None

        if unit_id and not scope.is_institutional and unit_id not in scope.unit_ids:
            raise PermissionDenied("Selected organizational unit is outside your authorized scope.")

        scoped_emps_qs = filter_employees_by_scope(
            Employee.objects.filter(employment_status__in=["ACTIVE", "ON_LEAVE", "SECONDED"]),
            user,
            allow_it_matching=True,
        )
        emp_ids = _scoped_unit_employee_ids(scoped_emps_qs, unit_id, office_id)

        daily_qs = AttendanceDailySummary.objects.filter(
            employee_id__in=emp_ids,
            attendance_date__gte=start_dt,
            attendance_date__lte=end_dt,
        )
        if schedule_id:
            daily_qs = daily_qs.filter(assigned_schedule_id=schedule_id)
        if status_filter:
            daily_qs = daily_qs.filter(attendance_status=status_filter)
        if review_filter:
            daily_qs = daily_qs.filter(hr_review_status=review_filter)

        # Distinct employee metrics (zero double-counting!)
        scheduled_emp_ids = set(
            daily_qs.exclude(attendance_status__in=["REST_DAY", "PUBLIC_HOLIDAY"])
            .values_list("employee_id", flat=True)
            .distinct()
        )
        bio_records_received_count = ExtractedAttendanceRecord.objects.filter(
            matched_employee_id__in=emp_ids,
            attendance_date__gte=start_dt,
            attendance_date__lte=end_dt,
            is_duplicate=False,
        ).count()
        emps_with_biometric_ids = set(
            daily_qs.exclude(biometric_quality__in=["NO_BIOMETRIC_RECORD", "NOT_APPLICABLE"])
            .values_list("employee_id", flat=True)
            .distinct()
        )
        incomplete_emp_ids = set(
            daily_qs.filter(
                biometric_quality__in=[
                    "IDENTICAL_TIMESTAMPS",
                    "MISSING_CHECK_IN",
                    "MISSING_CHECK_OUT",
                    "INCONSISTENT_SEQUENCE",
                ]
            )
            .values_list("employee_id", flat=True)
            .distinct()
        )
        complete_emp_ids = emps_with_biometric_ids - incomplete_emp_ids
        leave_emp_ids = set(
            daily_qs.filter(attendance_status__in=["APPROVED_LEAVE", "APPROVED_PERMISSION"])
            .values_list("employee_id", flat=True)
            .distinct()
        )
        duty_emp_ids = set(
            daily_qs.filter(attendance_status="OFFICIAL_DUTY")
            .values_list("employee_id", flat=True)
            .distinct()
        )
        shift_emp_ids = set(
            scoped_emps_qs.filter(
                id__in=emp_ids,
            )
            .filter(
                Q(default_schedule__is_shift_template=True)
                | Q(
                    weekly_shift_assignments__shift_date__gte=start_dt,
                    weekly_shift_assignments__shift_date__lte=end_dt,
                )
            )
            .values_list("id", flat=True)
            .distinct()
        )
        pending_verif_emp_ids = set(
            daily_qs.filter(
                hr_review_status__in=["PENDING_HR_VERIFICATION", "EXPLANATION_SUBMITTED", "SUPERVISOR_VERIFIED"]
            )
            .values_list("employee_id", flat=True)
            .distinct()
        )

        # Distribution charts (3 strictly separated dimensions)
        status_dist = [
            {"status": r["attendance_status"], "count": r["cnt"]}
            for r in daily_qs.values("attendance_status").annotate(cnt=Count("id")).order_by("-cnt")
        ]
        quality_dist = [
            {"quality": r["biometric_quality"], "count": r["cnt"]}
            for r in daily_qs.values("biometric_quality").annotate(cnt=Count("id")).order_by("-cnt")
        ]
        review_dist = [
            {"review_status": r["hr_review_status"], "count": r["cnt"]}
            for r in daily_qs.values("hr_review_status").annotate(cnt=Count("id")).order_by("-cnt")
        ]

        # Daily trends across the month
        trend_rows = (
            daily_qs.values("attendance_date", "attendance_status")
            .annotate(cnt=Count("id"))
            .order_by("attendance_date")
        )
        trends_by_day: dict[str, dict] = {}
        for tr in trend_rows:
            d_iso = tr["attendance_date"].isoformat()
            bucket = trends_by_day.setdefault(
                d_iso,
                {
                    "date": d_iso,
                    "on_time": 0,
                    "late": 0,
                    "official_duty": 0,
                    "approved_leave": 0,
                    "anomalies": 0,
                },
            )
            st = tr["attendance_status"]
            c = tr["cnt"]
            if st in {"ON_TIME", "PRESENT"}:
                bucket["on_time"] += c
            elif st == "LATE":
                bucket["late"] += c
            elif st == "OFFICIAL_DUTY":
                bucket["official_duty"] += c
            elif st in {"APPROVED_LEAVE", "APPROVED_PERMISSION"}:
                bucket["approved_leave"] += c
            elif st in {
                "IDENTICAL_TIMESTAMPS",
                "MISSING_CHECK_IN",
                "MISSING_CHECK_OUT",
                "NO_BIOMETRIC_RECORD",
                "INCOMPLETE_RECORD",
            }:
                bucket["anomalies"] += c

        # Pre-aggregate per-employee daily statistics across all scoped employees in ONE SQL query
        all_scoped_emp_objs = list(
            scoped_emps_qs.select_related("office", "primary_unit", "default_schedule")
            .filter(office_id=office_id)
            if office_id
            else scoped_emps_qs.select_related("office", "primary_unit", "default_schedule")
        )
        all_scoped_emp_ids = {e.id for e in all_scoped_emp_objs}
        base_period_daily_qs = AttendanceDailySummary.objects.filter(
            employee_id__in=all_scoped_emp_ids,
            attendance_date__gte=start_dt,
            attendance_date__lte=end_dt,
        )
        if schedule_id:
            base_period_daily_qs = base_period_daily_qs.filter(assigned_schedule_id=schedule_id)
        scoped_stats_by_emp = aggregate_employee_daily_stats(base_period_daily_qs)
        perf_by_emp = {
            e.id: compute_performance_metrics(scoped_stats_by_emp.get(e.id))
            for e in all_scoped_emp_objs
        }

        # Build fast OrganizationalUnit subtree membership in memory (zero N+1 queries, zero double-counting)
        all_active_units = list(
            OrganizationalUnit.objects.filter(is_archived=False).select_related("head_employee", "parent")
        )
        children_by_parent: dict[int | None, list[int]] = {}
        unit_by_id: dict[int, OrganizationalUnit] = {}
        for u in all_active_units:
            unit_by_id[u.id] = u
            children_by_parent.setdefault(u.parent_id, []).append(u.id)

        descendants_cache: dict[int, set[int]] = {}

        def _get_descendants_fast(uid: int) -> set[int]:
            if uid in descendants_cache:
                return descendants_cache[uid]
            res = {uid}
            for ch_id in children_by_parent.get(uid, []):
                res |= _get_descendants_fast(ch_id)
            descendants_cache[uid] = res
            return res

        emps_by_unit_direct: dict[int, set[int]] = {}
        for e in all_scoped_emp_objs:
            for uid_val in (e.primary_unit_id, e.directorate_id, e.section_id, e.subsection_id):
                if uid_val:
                    emps_by_unit_direct.setdefault(uid_val, set()).add(e.id)

        def _unit_subtree_emp_ids(uid: int) -> set[int]:
            out: set[int] = set()
            for d_uid in _get_descendants_fast(uid):
                out |= emps_by_unit_direct.get(d_uid, set())
            return out

        def _build_unit_perf_summary(u_obj: OrganizationalUnit, u_emp_ids: set[int]) -> dict:
            merged_counts = sum_metric_dicts(
                [scoped_stats_by_emp[eid] for eid in u_emp_ids if eid in scoped_stats_by_emp]
            )
            perf = compute_performance_metrics(merged_counts)
            evaluated_emps = [eid for eid in u_emp_ids if perf_by_emp.get(eid, {}).get("has_evaluated_activity")]
            underperforming_cnt = sum(
                1 for eid in evaluated_emps if perf_by_emp[eid]["performance_tier"] == "UNDERPERFORMING"
            )
            best_cnt = sum(
                1 for eid in evaluated_emps if perf_by_emp[eid]["performance_tier"] == "EXCELLENT"
            )
            return {
                "unit_id": u_obj.id,
                "code": u_obj.code,
                "name": u_obj.name,
                "unit_type": u_obj.unit_type,
                "parent_name": u_obj.parent.name if u_obj.parent_id else None,
                "is_official_organogram": u_obj.is_official_organogram,
                "head_name": u_obj.head_employee.full_name if u_obj.head_employee_id else None,
                "employee_count": len(u_emp_ids),
                "evaluated_employees": len(evaluated_emps),
                "best_staff_count": best_cnt,
                "underperforming_staff_count": underperforming_cnt,
                "on_time_records": perf["on_time_days"],
                "late_records": perf["late_days"],
                "official_duty_records": perf["official_duty_days"],
                "approved_leave_records": perf["leave_days"],
                "unverified_absence_records": perf["unverified_absence_days"],
                "pending_verification_records": perf["pending_reviews"],
                "worked_hours": perf["worked_hours"],
                "attendance_rate": perf["attendance_rate"],
                "punctuality_rate": perf["punctuality_rate"],
                "biometric_completion_rate": perf["biometric_completion_rate"],
                "performance_score": perf["performance_score"],
                "performance_tier": perf["performance_tier"],
                "has_evaluated_activity": perf["has_evaluated_activity"],
                "attention_reasons": perf["attention_reasons"],
            }

        # Selected Unit & Leader profile + Child Unit Comparisons (sorted descending by performance_score)
        selected_unit_info = None
        child_comparisons = []
        if unit_id:
            sel_u = unit_by_id.get(unit_id) or OrganizationalUnit.objects.select_related(
                "head_employee", "parent"
            ).filter(pk=unit_id).first()
            child_units = [unit_by_id[cid] for cid in children_by_parent.get(unit_id, []) if cid in unit_by_id]
            if sel_u:
                leader_summary = None
                if sel_u.head_employee_id:
                    leader_days = AttendanceDailySummary.objects.filter(
                        employee_id=sel_u.head_employee_id,
                        attendance_date__gte=start_dt,
                        attendance_date__lte=end_dt,
                    )
                    leader_summary = {
                        "employee_id": sel_u.head_employee_id,
                        "full_name": sel_u.head_employee.full_name,
                        "personnel_no": sel_u.head_employee.personnel_no,
                        "job_title": sel_u.head_employee.job_title,
                        "on_time_days": leader_days.filter(attendance_status__in=["ON_TIME", "PRESENT"]).count(),
                        "late_days": leader_days.filter(attendance_status="LATE").count(),
                        "official_duty_days": leader_days.filter(attendance_status="OFFICIAL_DUTY").count(),
                        "pending_verification_days": leader_days.filter(
                            hr_review_status="PENDING_HR_VERIFICATION"
                        ).count(),
                    }
                selected_unit_info = {
                    "id": sel_u.id,
                    "code": sel_u.code,
                    "name": sel_u.name,
                    "unit_type": sel_u.unit_type,
                    "is_official_organogram": sel_u.is_official_organogram,
                    "parent_id": sel_u.parent_id,
                    "parent_name": sel_u.parent.name if sel_u.parent_id else None,
                    "leader": leader_summary,
                }
        else:
            dg = next((u for u in all_active_units if u.code == "TBC-DG"), None)
            child_units = (
                [unit_by_id[cid] for cid in children_by_parent.get(dg.id, []) if cid in unit_by_id]
                if dg
                else []
            )

        for cu in child_units:
            if not scope.is_institutional and cu.id not in scope.unit_ids:
                continue
            cu_emp_ids = _unit_subtree_emp_ids(cu.id) & emp_ids
            child_comparisons.append(_build_unit_perf_summary(cu, cu_emp_ids))

        child_comparisons.sort(
            key=lambda r: (
                1 if r["has_evaluated_activity"] else 0,
                r["performance_score"],
                r["attendance_rate"],
                r["on_time_records"],
            ),
            reverse=True,
        )

        # Department / Section / Unit Overall Performance Rankings (Best Performing -> Underperforming)
        allowed_subtree_ids = _get_descendants_fast(unit_id) if unit_id else None
        dept_candidates: list[dict] = []
        for u_obj in all_active_units:
            if u_obj.code == "TBC-DG":
                continue
            if not scope.is_institutional and u_obj.id not in scope.unit_ids:
                continue
            if allowed_subtree_ids is not None and u_obj.id not in allowed_subtree_ids:
                continue
            u_emp_ids = _unit_subtree_emp_ids(u_obj.id) & emp_ids
            if not u_emp_ids:
                continue
            dept_candidates.append(_build_unit_perf_summary(u_obj, u_emp_ids))

        dept_candidates.sort(
            key=lambda r: (
                1 if r["has_evaluated_activity"] else 0,
                r["performance_score"],
                r["attendance_rate"],
                r["punctuality_rate"],
                r["on_time_records"],
            ),
            reverse=True,
        )
        for idx, d_rec in enumerate(dept_candidates, start=1):
            d_rec["rank"] = idx

        evaluated_depts = [d for d in dept_candidates if d["has_evaluated_activity"]]
        best_depts = [d for d in evaluated_depts if d["performance_tier"] != "UNDERPERFORMING"][:15]
        if not best_depts:
            best_depts = evaluated_depts[:10]

        underperforming_depts = [
            d
            for d in evaluated_depts
            if d["performance_tier"] == "UNDERPERFORMING"
            or d["underperforming_staff_count"] > 0
            or d["unverified_absence_records"] > 0
            or d["late_records"] > 0
        ]
        underperforming_depts.sort(
            key=lambda d: (
                0 if d["performance_tier"] == "UNDERPERFORMING" else 1,
                d["performance_score"],
                -d["unverified_absence_records"],
                -d["late_records"],
            )
        )

        # Mikocheni vs Tazara Two-Office Comparison
        office_comparison = []
        for off in Office.objects.filter(is_active=True):
            off_emp_ids = _scoped_unit_employee_ids(scoped_emps_qs, unit_id, off.id)
            off_daily = AttendanceDailySummary.objects.filter(
                employee_id__in=off_emp_ids,
                attendance_date__gte=start_dt,
                attendance_date__lte=end_dt,
            )
            office_comparison.append(
                {
                    "office_id": off.id,
                    "code": off.code,
                    "name": off.name,
                    "assigned_employees": len(off_emp_ids),
                    "on_time_records": off_daily.filter(attendance_status__in=["ON_TIME", "PRESENT"]).count(),
                    "late_records": off_daily.filter(attendance_status="LATE").count(),
                    "official_duty_records": off_daily.filter(attendance_status="OFFICIAL_DUTY").count(),
                    "approved_leave_records": off_daily.filter(
                        attendance_status__in=["APPROVED_LEAVE", "APPROVED_PERMISSION"]
                    ).count(),
                    "identical_timestamp_records": off_daily.filter(
                        biometric_quality="IDENTICAL_TIMESTAMPS"
                    ).count(),
                    "pending_verification_records": off_daily.filter(
                        hr_review_status__in=["PENDING_HR_VERIFICATION", "EXPLANATION_SUBMITTED"]
                    ).count(),
                }
            )

        # Interactive drill-down underlying employee records when user clicks any KPI/chart
        metric_map = {
            "all": emp_ids,
            "scheduled": scheduled_emp_ids,
            "with_biometric": emps_with_biometric_ids,
            "complete": complete_emp_ids,
            "incomplete": incomplete_emp_ids,
            "approved_leave": leave_emp_ids,
            "official_duty": duty_emp_ids,
            "shifts": shift_emp_ids,
            "pending_verification": pending_verif_emp_ids,
        }
        if metric_filter and metric_filter in metric_map:
            drill_ids = metric_map[metric_filter]
        elif status_filter or review_filter:
            drill_ids = set(daily_qs.values_list("employee_id", flat=True).distinct())
        else:
            drill_ids = emp_ids

        drill_emps = list(
            Employee.objects.filter(id__in=drill_ids)
            .select_related("office", "primary_unit", "default_schedule")
            .order_by("personnel_no")[:2000]
        )
        drill_emp_ids = [e.id for e in drill_emps]
        filtered_stats_by_emp = (
            aggregate_employee_daily_stats(daily_qs.filter(employee_id__in=drill_emp_ids))
            if (status_filter or review_filter)
            else scoped_stats_by_emp
        )

        drilldown_records = []
        tier_counts = {"EXCELLENT": 0, "SATISFACTORY": 0, "UNDERPERFORMING": 0, "NO_ACTIVITY": 0}
        for e in drill_emps:
            perf = compute_performance_metrics(filtered_stats_by_emp.get(e.id))
            tier_counts[perf["performance_tier"]] = tier_counts.get(perf["performance_tier"], 0) + 1
            drilldown_records.append(
                {
                    "employee_id": e.id,
                    "personnel_no": e.personnel_no,
                    "full_name": e.full_name,
                    "job_title": e.job_title,
                    "office_name": e.office.name,
                    "unit_id": e.primary_unit_id,
                    "unit_name": e.primary_unit.name,
                    "schedule_name": e.default_schedule.name if e.default_schedule_id else "Unassigned",
                    "on_time_days": perf["on_time_days"],
                    "late_days": perf["late_days"],
                    "early_departure_days": perf["early_departure_days"],
                    "official_duty_days": perf["official_duty_days"],
                    "leave_days": perf["leave_days"],
                    "weekend_duty_days": perf["weekend_duty_days"],
                    "identical_timestamps": perf["identical_timestamps"],
                    "incomplete_biometric_days": perf["incomplete_biometric_days"],
                    "unverified_absence_days": perf["unverified_absence_days"],
                    "pending_reviews": perf["pending_reviews"],
                    "actionable_days": perf["actionable_days"],
                    "worked_minutes": perf["worked_minutes"],
                    "worked_hours": perf["worked_hours"],
                    "late_minutes": perf["late_minutes"],
                    "attendance_rate": perf["attendance_rate"],
                    "punctuality_rate": perf["punctuality_rate"],
                    "biometric_completion_rate": perf["biometric_completion_rate"],
                    "performance_score": perf["performance_score"],
                    "performance_tier": perf["performance_tier"],
                    "has_evaluated_activity": perf["has_evaluated_activity"],
                    "attention_reasons": perf["attention_reasons"],
                }
            )

        # Default institutional ordering: DESCENDING from Best Performing Employee -> Lowest Performing
        drilldown_records.sort(key=employee_descending_sort_key, reverse=True)
        for idx, rec in enumerate(drilldown_records, start=1):
            rec["rank"] = idx

        evaluated_emp_records = [r for r in drilldown_records if r["has_evaluated_activity"]]
        best_performing_employees = [
            r for r in evaluated_emp_records if r["performance_tier"] != "UNDERPERFORMING"
        ][:50]
        if not best_performing_employees:
            best_performing_employees = evaluated_emp_records[:25]

        underperforming_employees = [
            r
            for r in evaluated_emp_records
            if r["performance_tier"] == "UNDERPERFORMING"
            or r["unverified_absence_days"] > 0
            or r["late_days"] >= 2
            or r["incomplete_biometric_days"] >= 2
        ]
        underperforming_employees.sort(key=employee_underperforming_sort_key)

        return Response(
            {
                "period": {"year": year, "month": month},
                "date_range": date_range_meta,
                "available_periods": available_periods,
                "selected_unit": selected_unit_info,
                "kpis": {
                    "total_assigned_employees": len(emp_ids),
                    "employees_scheduled": len(scheduled_emp_ids),
                    "biometric_records_received": bio_records_received_count,
                    "employees_with_biometric_records": len(emps_with_biometric_ids),
                    "employees_with_complete_records": len(complete_emp_ids),
                    "employees_with_incomplete_records": len(incomplete_emp_ids),
                    "employees_on_approved_leave": len(leave_emp_ids),
                    "employees_on_official_duty": len(duty_emp_ids),
                    "employees_assigned_to_shifts": len(shift_emp_ids),
                    "employees_with_pending_verification": len(pending_verif_emp_ids),
                },
                "methodology_note": CLASSIFICATION_LEGEND,
                "attendance_distribution": status_dist,
                "biometric_quality_distribution": quality_dist,
                "hr_review_distribution": review_dist,
                "daily_trends": list(trends_by_day.values()),
                "child_unit_comparisons": child_comparisons,
                "office_comparison": office_comparison,
                "drilldown_employees": drilldown_records,
                "employee_performance": {
                    "best_performing": best_performing_employees,
                    "underperforming": underperforming_employees,
                    "tier_counts": tier_counts,
                },
                "department_performance": {
                    "all_ranked_descending": dept_candidates,
                    "best_performing": best_depts,
                    "underperforming": underperforming_depts,
                },
            }
        )


class ReportCatalogView(APIView):
    permission_classes = [ActiveChangedPasswordPermission]

    def get(self, request):
        return Response({"reports": REPORT_CATALOG, "methodology_note": CLASSIFICATION_LEGEND})


class GenerateInstitutionalReportView(APIView):
    permission_classes = [ActiveChangedPasswordPermission]

    def get(self, request):
        assert_has_permission(request.user, ["reports.export", "analytics.view_institutional", "analytics.view_scoped"])

        report_code = (request.query_params.get("report_code") or "INSTITUTIONAL_MONTHLY").upper()
        export_format = (request.query_params.get("export_format") or "json").lower()
        start_dt, end_dt, year, month, date_range_meta = resolve_date_window(request.query_params)
        period_label = date_range_meta["label"]
        unit_id_raw = request.query_params.get("unit_id")
        office_id_raw = request.query_params.get("office_id")
        emp_id_raw = request.query_params.get("employee_id")

        unit_id = int(unit_id_raw) if (unit_id_raw and str(unit_id_raw).isdigit()) else None
        office_id = int(office_id_raw) if (office_id_raw and str(office_id_raw).isdigit()) else None
        employee_id = int(emp_id_raw) if (emp_id_raw and str(emp_id_raw).isdigit()) else None

        catalog_item = next((c for c in REPORT_CATALOG if c["code"] == report_code), None)
        if not catalog_item:
            return Response({"detail": f"Unknown report_code '{report_code}'."}, status=400)

        if unit_id and not can_manage_unit(request.user, unit_id):
            raise PermissionDenied("Unit is outside your authorized scope.")
        if employee_id and not can_access_employee(request.user, employee_id):
            raise PermissionDenied("Employee is outside your authorized scope.")

        scoped_emps = filter_employees_by_scope(Employee.objects.all(), request.user)
        emp_ids = _scoped_unit_employee_ids(scoped_emps, unit_id, office_id)
        if employee_id:
            emp_ids = emp_ids & {employee_id}

        unit_obj = OrganizationalUnit.objects.filter(pk=unit_id).first() if unit_id else None
        office_obj = Office.objects.filter(pk=office_id).first() if office_id else None

        daily_qs = AttendanceDailySummary.objects.filter(
            employee_id__in=emp_ids,
            attendance_date__gte=start_dt,
            attendance_date__lte=end_dt,
        ).select_related("employee__office", "employee__primary_unit", "assigned_schedule").order_by(
            "attendance_date", "employee__personnel_no"
        )

        columns: list[str] = []
        rows: list[list] = []
        summary: dict[str, int | str] = {
            "distinct_employees_in_scope": len(emp_ids),
            "biometric_records_captured": ExtractedAttendanceRecord.objects.filter(
                matched_employee_id__in=emp_ids,
                attendance_date__gte=start_dt,
                attendance_date__lte=end_dt,
                is_duplicate=False,
            ).count(),
        }

        if report_code in {
            "INSTITUTIONAL_MONTHLY",
            "DIRECTORATE_ATTENDANCE",
            "SECTION_ATTENDANCE",
            "TEAM_ATTENDANCE",
        }:
            columns = [
                "Rank",
                "Personnel No.",
                "Employee Name",
                "Office",
                "Organizational Unit",
                "Performance Score (%)",
                "On Time / Present Days",
                "Late Days",
                "Official Duty Days",
                "Approved Leave Days",
                "Identical Timestamps (Data Quality)",
                "Missing Biometric Days",
                "Pending HR Verification",
            ]
            rep_stats = aggregate_employee_daily_stats(daily_qs)
            emps = list(Employee.objects.filter(id__in=emp_ids).select_related("office", "primary_unit"))
            scored_rows = []
            for e in emps:
                perf = compute_performance_metrics(rep_stats.get(e.id))
                scored_rows.append((perf, e))
            scored_rows.sort(
                key=lambda pair: employee_descending_sort_key(pair[0]),
                reverse=True,
            )
            for idx, (perf, e) in enumerate(scored_rows, start=1):
                rows.append(
                    [
                        idx,
                        e.personnel_no,
                        e.full_name,
                        e.office.code,
                        e.primary_unit.name,
                        f"{perf['performance_score']:.1f}%",
                        perf["on_time_days"],
                        perf["late_days"],
                        perf["official_duty_days"],
                        perf["leave_days"],
                        perf["identical_timestamps"],
                        perf["unverified_absence_days"],
                        perf["pending_reviews"],
                    ]
                )
            summary["on_time_day_records"] = daily_qs.filter(attendance_status__in=["ON_TIME", "PRESENT"]).count()
            summary["official_duty_day_records"] = daily_qs.filter(attendance_status="OFFICIAL_DUTY").count()
            summary["approved_leave_day_records"] = daily_qs.filter(
                attendance_status__in=["APPROVED_LEAVE", "APPROVED_PERMISSION"]
            ).count()
            summary["pending_hr_verification_records"] = daily_qs.filter(
                hr_review_status__in=["PENDING_HR_VERIFICATION", "EXPLANATION_SUBMITTED"]
            ).count()

        elif report_code == "INDIVIDUAL_EMPLOYEE":
            columns = [
                "Date",
                "Personnel No.",
                "Employee Name",
                "Assigned Schedule",
                "First Check In",
                "Last Check Out",
                "Compliance / Activity Status",
                "Biometric Quality",
                "HR Review Status",
            ]
            for d in daily_qs:
                rows.append(
                    [
                        d.attendance_date.isoformat(),
                        d.employee.personnel_no,
                        d.employee.full_name,
                        d.assigned_schedule.name if d.assigned_schedule_id else "Unassigned",
                        d.first_check_in.strftime("%H:%M") if d.first_check_in else "--",
                        d.last_check_out.strftime("%H:%M") if d.last_check_out else "--",
                        d.attendance_status,
                        d.biometric_quality,
                        d.hr_review_status,
                    ]
                )
            summary["total_daily_rows"] = len(rows)

        elif report_code in {
            "LATE_ARRIVAL",
            "EARLY_DEPARTURE",
            "MISSING_CHECK_IN",
            "MISSING_CHECK_OUT",
            "IDENTICAL_TIMESTAMP",
        }:
            filter_map = {
                "LATE_ARRIVAL": Q(late_minutes__gt=0),
                "EARLY_DEPARTURE": Q(early_departure_minutes__gt=0),
                "MISSING_CHECK_IN": Q(attendance_status="MISSING_CHECK_IN"),
                "MISSING_CHECK_OUT": Q(attendance_status="MISSING_CHECK_OUT"),
                "IDENTICAL_TIMESTAMP": Q(biometric_quality="IDENTICAL_TIMESTAMPS"),
            }
            sub_qs = daily_qs.filter(filter_map[report_code])
            columns = [
                "Date",
                "Personnel No.",
                "Employee Name",
                "Office",
                "Unit",
                "Assigned Schedule",
                "First Check In",
                "Last Check Out",
                "Late Mins",
                "Early Dep Mins",
                "HR Review Status",
            ]
            for d in sub_qs:
                rows.append(
                    [
                        d.attendance_date.isoformat(),
                        d.employee.personnel_no,
                        d.employee.full_name,
                        d.employee.office.code,
                        d.employee.primary_unit.name,
                        d.assigned_schedule.code if d.assigned_schedule_id else "--",
                        d.first_check_in.strftime("%H:%M") if d.first_check_in else "--",
                        d.last_check_out.strftime("%H:%M") if d.last_check_out else "--",
                        d.late_minutes,
                        d.early_departure_minutes,
                        d.hr_review_status,
                    ]
                )
            summary["matching_records"] = len(rows)
            summary["distinct_affected_employees"] = sub_qs.values("employee_id").distinct().count()

        elif report_code in {"OFFICIAL_DUTY", "EMPLOYEE_TRAVEL"}:
            duty_qs = OfficialDutyAssignment.objects.filter(
                employee_id__in=emp_ids,
                start_date__lte=end_dt,
                end_date__gte=start_dt,
            ).select_related("employee__office", "employee__primary_unit")
            if report_code == "EMPLOYEE_TRAVEL":
                duty_qs = duty_qs.filter(
                    assignment_type__in=["REGIONAL_TRAVEL", "REGIONAL_ASSIGNMENT", "OUTSIDE_BROADCASTING", "FIELD_REPORTING"]
                )
            columns = [
                "Personnel No.",
                "Employee Name",
                "Unit",
                "Type",
                "Title",
                "Destination",
                "Region",
                "Start Date",
                "End Date",
                "Actual Return",
                "Approval Status",
            ]
            for dt in duty_qs:
                rows.append(
                    [
                        dt.employee.personnel_no,
                        dt.employee.full_name,
                        dt.employee.primary_unit.name,
                        dt.get_assignment_type_display(),
                        dt.title,
                        dt.destination,
                        dt.region,
                        dt.start_date.isoformat(),
                        dt.end_date.isoformat(),
                        dt.actual_return_date.isoformat() if dt.actual_return_date else "--",
                        dt.status,
                    ]
                )
            summary["assignments_count"] = len(rows)

        elif report_code == "LEAVE_AND_EXCUSE":
            lv_qs = LeaveRecord.objects.filter(
                employee_id__in=emp_ids, start_date__lte=end_dt, end_date__gte=start_dt
            ).select_related("employee__primary_unit")
            ex_qs = AttendanceExceptionRequest.objects.filter(
                employee_id__in=emp_ids, start_date__lte=end_dt, end_date__gte=start_dt
            ).select_related("employee__primary_unit")
            columns = [
                "Category",
                "Personnel No.",
                "Employee Name",
                "Unit",
                "Reason / Type",
                "Start Date",
                "End Date",
                "Status",
            ]
            for lv in lv_qs:
                rows.append(
                    [
                        "Leave Record",
                        lv.employee.personnel_no,
                        lv.employee.full_name,
                        lv.employee.primary_unit.name,
                        lv.get_leave_type_display(),
                        lv.start_date.isoformat(),
                        lv.end_date.isoformat(),
                        lv.status,
                    ]
                )
            for ex in ex_qs:
                rows.append(
                    [
                        "Exception / Explanation",
                        ex.employee.personnel_no,
                        ex.employee.full_name,
                        ex.employee.primary_unit.name,
                        ex.get_reason_category_display(),
                        ex.start_date.isoformat(),
                        ex.end_date.isoformat(),
                        ex.status,
                    ]
                )
            summary["total_leave_and_excuse_records"] = len(rows)

        elif report_code == "WEEKLY_SHIFT_SCHEDULE":
            sh_qs = WeeklyShiftAssignment.objects.filter(
                employee_id__in=emp_ids,
                shift_date__gte=start_dt,
                shift_date__lte=end_dt,
            ).select_related("employee__primary_unit", "schedule", "updated_by")
            columns = [
                "Shift Date",
                "Personnel No.",
                "Employee Name",
                "Unit",
                "Assignment Type",
                "Schedule",
                "Published",
                "Revision",
                "Updated By",
            ]
            for s in sh_qs:
                rows.append(
                    [
                        s.shift_date.isoformat(),
                        s.employee.personnel_no,
                        s.employee.full_name,
                        s.employee.primary_unit.name,
                        s.assignment_type,
                        s.schedule.name if s.schedule_id else "Rest / Off",
                        "Yes" if s.is_published else "Draft",
                        s.revision_number,
                        s.updated_by.username if s.updated_by_id else "system",
                    ]
                )
            summary["shift_assignments_count"] = len(rows)

        elif report_code in {"BIOMETRIC_DATA_QUALITY", "HR_UNRESOLVED_CASES"}:
            anom_qs = AttendanceAnomaly.objects.filter(
                Q(employee_id__in=emp_ids) | Q(employee__isnull=True),
                anomaly_date__gte=start_dt,
                anomaly_date__lte=end_dt,
            ).select_related("employee__primary_unit", "employee__office")
            if report_code == "HR_UNRESOLVED_CASES":
                anom_qs = anom_qs.filter(status__in=["OPEN", "EXPLANATION_SUBMITTED", "UNDER_REVIEW"])
            columns = [
                "Date",
                "Personnel No.",
                "Employee Name",
                "Office",
                "Unit",
                "Anomaly Type",
                "Severity",
                "Status",
                "Description / Explanation",
            ]
            for a in anom_qs:
                rows.append(
                    [
                        a.anomaly_date.isoformat(),
                        a.personnel_no or "--",
                        a.employee.full_name if a.employee_id else "Unmapped / Institutional",
                        a.employee.office.code if a.employee_id else "--",
                        a.employee.primary_unit.name if a.employee_id else "--",
                        a.anomaly_type,
                        a.severity,
                        a.status,
                        f"{a.description}" + (f" | Employee Note: {a.employee_explanation}" if a.employee_explanation else ""),
                    ]
                )
            summary["anomalies_listed"] = len(rows)

        elif report_code == "OFFICE_COMPARISON":
            columns = [
                "Office Code",
                "Office Name",
                "Assigned Employees",
                "Biometric Rows Captured",
                "On Time / Present Days",
                "Late Days",
                "Official Duty Days",
                "Approved Leave Days",
                "Identical Timestamps",
                "Pending HR Verification",
            ]
            for off in Office.objects.filter(is_active=True):
                o_emp_ids = _scoped_unit_employee_ids(scoped_emps, unit_id, off.id)
                od = AttendanceDailySummary.objects.filter(
                    employee_id__in=o_emp_ids,
                    attendance_date__gte=start_dt,
                    attendance_date__lte=end_dt,
                )
                bio_cnt = ExtractedAttendanceRecord.objects.filter(
                    resolved_office=off,
                    attendance_date__gte=start_dt,
                    attendance_date__lte=end_dt,
                    is_duplicate=False,
                ).count()
                rows.append(
                    [
                        off.code,
                        off.name,
                        len(o_emp_ids),
                        bio_cnt,
                        od.filter(attendance_status__in=["ON_TIME", "PRESENT"]).count(),
                        od.filter(attendance_status="LATE").count(),
                        od.filter(attendance_status="OFFICIAL_DUTY").count(),
                        od.filter(attendance_status__in=["APPROVED_LEAVE", "APPROVED_PERMISSION"]).count(),
                        od.filter(biometric_quality="IDENTICAL_TIMESTAMPS").count(),
                        od.filter(hr_review_status__in=["PENDING_HR_VERIFICATION", "EXPLANATION_SUBMITTED"]).count(),
                    ]
                )
            summary["offices_compared"] = len(rows)

        payload = {
            "metadata": {
                "report_code": report_code,
                "report_number": catalog_item["number"],
                "title": catalog_item["title"],
                "institution": "Tanzania Broadcasting Corporation (TBC)",
                "period_label": period_label,
                "unit_label": unit_obj.name if unit_obj else "All Authorized Organizational Units",
                "office_label": office_obj.name if office_obj else "Mikocheni & Tazara (Consolidated)",
                "generated_at": timezone.now().strftime("%Y-%m-%d %H:%M:%S %Z"),
                "generated_by": request.user.username,
                "methodology_note": CLASSIFICATION_LEGEND,
            },
            "summary": summary,
            "columns": columns,
            "rows": rows,
        }

        record_audit(
            actor=request.user,
            action="REPORT_GENERATED",
            module="REPORTS",
            target_type="InstitutionalReport",
            target_id=report_code,
            request=request,
            after_state={"format": export_format, "period": period_label, "rows": len(rows)},
        )

        safe_period_slug = period_label.replace(" ", "_").replace(":", "-")
        filename_stem = f"tbc_{report_code.lower()}_{safe_period_slug}"
        if export_format == "pdf":
            pdf_bytes = render_report_pdf(payload)
            resp = HttpResponse(pdf_bytes, content_type="application/pdf")
            resp["Content-Disposition"] = f'attachment; filename="{filename_stem}.pdf"'
            return resp
        if export_format in {"xlsx", "excel"}:
            xlsx_bytes = render_report_excel(payload)
            resp = HttpResponse(
                xlsx_bytes,
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            resp["Content-Disposition"] = f'attachment; filename="{filename_stem}.xlsx"'
            return resp
        if export_format == "csv":
            csv_bytes = render_report_csv(payload)
            resp = HttpResponse(csv_bytes, content_type="text/csv; charset=utf-8")
            resp["Content-Disposition"] = f'attachment; filename="{filename_stem}.csv"'
            return resp

        return Response(payload)
