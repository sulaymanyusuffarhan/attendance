"""
Seeds clearly marked anonymized TBC development data (ONLY for development/demo environments)
and processes a real generated ZKTeco First-In-Last-Out PDF through the full deterministic pipeline.
"""
from datetime import date, timedelta
from pathlib import Path

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand

from apps.biometrics.models import UploadedReport
from apps.biometrics.parser import validate_pdf_bytes
from apps.biometrics.services import execute_report_processing
from apps.core.models import Role, SystemSetting, User, UserRole
from apps.core.services import ensure_rbac_seeded
from apps.operations.models import (
    AttendanceExceptionRequest,
    LeaveRecord,
    OfficialDutyAssignment,
)
from apps.organization.models import Employee, OrganizationalUnit
from apps.organization.services import create_employee_and_account, seed_official_tbc_structure
from apps.schedules.models import WeeklyShiftPlan, seed_default_schedules_and_holidays
from apps.schedules.services import upsert_weekly_shift_assignment
from samples.generate_sample_zkteco_pdf import build_sample_zkteco_pdf_bytes


class Command(BaseCommand):
    help = "Seeds anonymized TBC development data (roles, organogram, schedules, demo accounts, duties, leaves, shifts, and processed ZKTeco PDF)."

    def handle(self, *args, **options):
        if not settings.DEBUG and getattr(settings, "SECURE_SSL_REDIRECT", False):
            self.stderr.write("Refusing to seed sample development data in production mode.")
            return

        ensure_rbac_seeded()
        org = seed_official_tbc_structure()
        schedules = seed_default_schedules_and_holidays()
        mik = org["mikocheni"]
        taz = org["tazara"]
        units = org["units"]

        # Seed default system settings
        default_settings = [
            ("normal_earliest_arrival", {"value": "07:30"}, "SCHEDULES", "Earliest permitted arrival for normal office schedule"),
            ("normal_reporting_time", {"value": "08:00"}, "SCHEDULES", "Standard reporting time for normal office schedule"),
            ("normal_grace_minutes", {"value": 15}, "SCHEDULES", "Arrival grace period in minutes"),
            ("normal_departure_time", {"value": "17:00"}, "SCHEDULES", "Expected normal office departure time"),
            ("repeated_anomaly_threshold", {"value": 3}, "ATTENDANCE", "Unresolved anomaly threshold triggering repeated-anomaly alert"),
            ("audit_retention_days", {"value": 2555}, "SECURITY", "7-year institutional audit & attendance retention policy"),
            ("email_notifications_enabled", {"value": False}, "NOTIFICATIONS", "Enable institutional SMTP email dispatch"),
        ]
        for key, val, cat, desc in default_settings:
            SystemSetting.objects.get_or_create(
                key=key,
                defaults={"value": val, "category": cat, "description": desc},
            )

        if Employee.objects.filter(personnel_no="000000001").exists():
            # Ensure Broadcasting Systems Team also has its dedicated Team Lead wired idempotently
            bcast_lead = Employee.objects.filter(personnel_no="000000006").first()
            if bcast_lead and units.get("TEAM-BCAST"):
                if units["TEAM-BCAST"].head_employee_id != bcast_lead.id:
                    units["TEAM-BCAST"].head_employee = bcast_lead
                    units["TEAM-BCAST"].save(update_fields=["head_employee"])
                tl_role = Role.objects.filter(code=Role.TEAM_LEAD).first()
                if tl_role and bcast_lead.user_id:
                    UserRole.objects.get_or_create(
                        user_id=bcast_lead.user_id,
                        role=tl_role,
                        organizational_unit=units["TEAM-BCAST"],
                        defaults={"is_active": True},
                    )
            self.stdout.write(self.style.SUCCESS("Development sample data is already seeded."))
            return

        # Create clearly labeled development test accounts with known local dev password
        dev_pass = "TbcDev@2026!"

        # System Admin bootstrap account
        sys_admin, _ = User.objects.get_or_create(
            username="sys.admin",
            defaults={
                "email": "sys.admin@dev.tbc.local",
                "full_name": "Athumani Msuya [DEV System Admin]",
                "is_staff": True,
                "is_superuser": True,
                "must_change_password": False,
            },
        )
        sys_admin.set_password(dev_pass)
        sys_admin.must_change_password = False
        sys_admin.save()
        UserRole.objects.get_or_create(
            user=sys_admin,
            role=Role.objects.get(code=Role.SYSTEM_ADMIN),
            defaults={"is_active": True},
        )

        sample_employees = [
            # (pno, fname, mname, sname, office, unit_code, title, sched_code, extra_roles)
            ("000000001", "Baraka", "J.", "Kileo", mik, "SEC-ICT", "Senior ICT Infrastructure Officer", "SCHED_D", [(Role.IT_ADMIN, None)]),
            ("000000002", "Neema", "A.", "Mwakasege", mik, "SEC-HRM", "Principal Human Resource Officer", "SCHED_D", [(Role.HR_ADMIN, None)]),
            ("000000003", "Juma", "S.", "Nchimbi", mik, "DIR-TECH", "Director of Technical Services", "SCHED_D", [(Role.DIRECTOR, "DIR-TECH")]),
            ("000000004", "Halima", "M.", "Kassim", mik, "SEC-ICT", "ICT Services Section Manager", "SCHED_D", [(Role.SECTION_MANAGER, "SEC-ICT")]),
            ("000000005", "Kelvin", "P.", "Mushi", mik, "TEAM-NETSEC", "Network & Security Team Lead", "SCHED_A", [(Role.TEAM_LEAD, "TEAM-NETSEC"), (Role.SHIFT_COORDINATOR, "SEC-ICT")]),
            ("000000006", "Zawadi", "R.", "Komba", mik, "TEAM-BCAST", "Broadcasting Systems Team Lead", "SCHED_C", [(Role.TEAM_LEAD, "TEAM-BCAST")]),
            ("000000007", "Omary", "H.", "Saidi", mik, "SEC-STUDIO", "Studio Broadcast Technician", "SCHED_B", []),
            ("000000008", "Rehema", "L.", "Mtui", mik, "SEC-TV-ED", "Senior Television Field Reporter", "SCHED_D", []),
            ("000000009", "Daudi", "E.", "Mwinyi", taz, "SEC-PUB-RAD", "Radio Broadcast Producer", "SCHED_D", [(Role.SECTION_MANAGER, "SEC-PUB-RAD")]),
            ("000000010", "Salma", "K.", "Bakari", taz, "SEC-COM-RAD", "Commercial Radio Presenter", "SCHED_D", []),
            ("000000011", "Godfrey", "T.", "Massawe", taz, "SEC-MKT", "Marketing & Client Relations Officer", "SCHED_D", []),
            ("000000012", "Upendo", "C.", "Lyimo", mik, "UNIT-FINANCE", "Senior Accountant", "SCHED_D", [(Role.HR_OFFICER, None)]),
            ("000000015", "Faraja", "D.", "Mwangosi", taz, "UNIT-LIBRARY", "Broadcast Archivist & Librarian", "SCHED_D", []),
        ]

        emp_map: dict[str, Employee] = {}
        for pno, fn, mn, sn, off, u_code, title, s_code, extra_roles in sample_employees:
            emp, _ = create_employee_and_account(
                personnel_no=pno,
                first_name=fn,
                middle_name=mn,
                surname=sn,
                official_email=f"{fn.lower()}.{sn.lower()}@dev.tbc.local",
                phone_number=f"+25571300{pno[-4:]}",
                office=off,
                primary_unit=units[u_code],
                job_title=title,
                default_schedule=schedules[s_code],
                assignment_effective_date=date(2026, 1, 1),
                actor=sys_admin,
            )
            # For demo convenience in local dev, set predictable dev password on seeded demo users
            # EXCEPT leave one dedicated first-login test user if needed; new UI-created employees always get random one-time passwords!
            emp.user.set_password(dev_pass)
            emp.user.must_change_password = False
            emp.user.save(update_fields=["password", "must_change_password"])

            for r_code, scope_u_code in extra_roles:
                role_obj = Role.objects.get(code=r_code)
                scope_unit = units[scope_u_code] if scope_u_code else None
                UserRole.objects.get_or_create(
                    user=emp.user,
                    role=role_obj,
                    organizational_unit=scope_unit,
                    defaults={"is_active": True, "assigned_by": sys_admin},
                )
            emp_map[pno] = emp

        # Wire unit leaders & reporting managers
        units["DIR-TECH"].head_employee = emp_map["000000003"]
        units["DIR-TECH"].save(update_fields=["head_employee"])
        units["SEC-ICT"].head_employee = emp_map["000000004"]
        units["SEC-ICT"].save(update_fields=["head_employee"])
        units["TEAM-NETSEC"].head_employee = emp_map["000000005"]
        units["TEAM-NETSEC"].save(update_fields=["head_employee"])
        units["TEAM-BCAST"].head_employee = emp_map["000000006"]
        units["TEAM-BCAST"].save(update_fields=["head_employee"])
        units["SEC-PUB-RAD"].head_employee = emp_map["000000009"]
        units["SEC-PUB-RAD"].save(update_fields=["head_employee"])

        emp_map["000000004"].reporting_manager = emp_map["000000003"]
        emp_map["000000004"].save(update_fields=["reporting_manager"])
        emp_map["000000001"].reporting_manager = emp_map["000000004"]
        emp_map["000000001"].save(update_fields=["reporting_manager"])
        emp_map["000000005"].reporting_manager = emp_map["000000004"]
        emp_map["000000005"].save(update_fields=["reporting_manager"])

        # Seed Weekly Shift Plan & Assignments for November 2026
        monday_w1 = date(2026, 11, 2)
        plan, _ = WeeklyShiftPlan.objects.get_or_create(
            organizational_unit=units["DIR-TECH"],
            week_start_date=monday_w1,
            defaults={
                "week_end_date": monday_w1 + timedelta(days=6),
                "status": "PUBLISHED",
                "created_by": emp_map["000000005"].user,
                "published_by": emp_map["000000004"].user,
            },
        )
        for offset in range(12):
            d = monday_w1 + timedelta(days=offset)
            # Zawadi (000000006): Mon-Thu Overnight Shift C, Fri-Sun Rest Days
            upsert_weekly_shift_assignment(
                employee=emp_map["000000006"],
                shift_date=d,
                assignment_type="SHIFT" if d.weekday() in {0, 1, 2, 3} else "REST_DAY",
                schedule=schedules["SCHED_C"] if d.weekday() in {0, 1, 2, 3} else None,
                plan=plan,
                actor=emp_map["000000005"].user,
                is_published=True,
            )
            # Kelvin (000000005): Mon-Sat Morning Shift A, Sun Rest Day
            upsert_weekly_shift_assignment(
                employee=emp_map["000000005"],
                shift_date=d,
                assignment_type="SHIFT" if d.weekday() != 6 else "REST_DAY",
                schedule=schedules["SCHED_A"] if d.weekday() != 6 else None,
                plan=plan,
                actor=emp_map["000000005"].user,
                is_published=True,
            )

        # Seed Approved Official Duty (Rehema on Outside Broadcasting in Dodoma 2026-11-04 to 2026-11-06)
        OfficialDutyAssignment.objects.create(
            employee=emp_map["000000008"],
            assignment_type="OUTSIDE_BROADCASTING",
            title="Parliamentary Session Live Outside Broadcast",
            description="TBC1 & TBC Taifa live coverage team deployed to Dodoma.",
            destination="Dodoma Parliamentary Grounds",
            region="Dodoma",
            start_date=date(2026, 11, 4),
            end_date=date(2026, 11, 6),
            expected_return_date=date(2026, 11, 7),
            responsible_supervisor=emp_map["000000003"],
            status="APPROVED",
            created_by=emp_map["000000002"].user,
            approved_by=emp_map["000000002"].user,
        )

        # Seed Approved Annual Leave (Upendo 2026-11-02 to 2026-11-06)
        LeaveRecord.objects.create(
            employee=emp_map["000000012"],
            leave_type="ANNUAL_LEAVE",
            start_date=date(2026, 11, 2),
            end_date=date(2026, 11, 6),
            description="Approved annual leave.",
            status="APPROVED",
            created_by=emp_map["000000002"].user,
            approved_by=emp_map["000000002"].user,
        )

        # Seed a Pending Employee Explanation Request (Salma explaining identical timestamp on 2026-11-03)
        AttendanceExceptionRequest.objects.create(
            employee=emp_map["000000010"],
            submitted_by=emp_map["000000010"].user,
            is_on_behalf=False,
            reason_category="IDENTICAL_TIMESTAMPS",
            start_date=date(2026, 11, 3),
            end_date=date(2026, 11, 3),
            description="Tazara main gate biometric terminal was unresponsive at 17:10 departure; security logbook signed.",
            status="SUBMITTED",
            approval_stage="HR",
        )

        # Generate sample PDF on disk AND ingest it through the real ZKTeco processing pipeline!
        pdf_bytes = build_sample_zkteco_pdf_bytes(date(2026, 11, 2), date(2026, 11, 13))
        sample_pdf_path = Path(settings.BASE_DIR) / "samples" / "zkteco_filo_november_2026.pdf"
        sample_pdf_path.parent.mkdir(parents=True, exist_ok=True)
        sample_pdf_path.write_bytes(pdf_bytes)

        sha256_hash = validate_pdf_bytes(pdf_bytes)
        report = UploadedReport.objects.create(
            original_filename="zkteco_filo_november_2026.pdf",
            file_size_bytes=len(pdf_bytes),
            sha256_hash=sha256_hash,
            source_system="ZKTime Web 2.0.4.14958",
            report_type="FIRST_IN_LAST_OUT",
            status="QUEUED",
            uploaded_by=emp_map["000000001"].user,
        )
        report.file.save("zkteco_filo_november_2026.pdf", ContentFile(pdf_bytes), save=True)
        execute_report_processing(report.id, triggered_by_id=emp_map["000000001"].user.id)
        report.refresh_from_db()

        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded TBC development dataset & processed sample ZKTeco PDF ({report.summary.get('rows_extracted')} rows)."
            )
        )
