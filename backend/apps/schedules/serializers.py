from rest_framework import serializers

from .models import (
    PublicHoliday,
    ScheduleAssignment,
    WeeklyShiftAssignment,
    WeeklyShiftPlan,
    WorkSchedule,
)


class WorkScheduleSerializer(serializers.ModelSerializer):
    class Meta:
        model = WorkSchedule
        fields = [
            "id",
            "code",
            "name",
            "category",
            "earliest_arrival",
            "start_time",
            "end_time",
            "grace_minutes",
            "early_departure_grace_minutes",
            "crosses_midnight",
            "working_days",
            "is_shift_template",
            "is_active",
            "description",
            "created_at",
            "updated_at",
        ]


class ScheduleAssignmentSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source="employee.full_name", read_only=True)
    personnel_no = serializers.CharField(source="employee.personnel_no", read_only=True)
    schedule_name = serializers.CharField(source="schedule.name", read_only=True)
    schedule_code = serializers.CharField(source="schedule.code", read_only=True)
    assigned_by_username = serializers.CharField(source="assigned_by.username", read_only=True, default=None)

    class Meta:
        model = ScheduleAssignment
        fields = [
            "id",
            "employee",
            "employee_name",
            "personnel_no",
            "schedule",
            "schedule_name",
            "schedule_code",
            "effective_from",
            "effective_to",
            "reason",
            "assigned_by",
            "assigned_by_username",
            "created_at",
        ]


class WeeklyShiftAssignmentSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source="employee.full_name", read_only=True)
    personnel_no = serializers.CharField(source="employee.personnel_no", read_only=True)
    schedule_name = serializers.CharField(source="schedule.name", read_only=True, default=None)
    schedule_code = serializers.CharField(source="schedule.code", read_only=True, default=None)
    updated_by_username = serializers.CharField(source="updated_by.username", read_only=True, default=None)

    class Meta:
        model = WeeklyShiftAssignment
        fields = [
            "id",
            "plan",
            "employee",
            "employee_name",
            "personnel_no",
            "shift_date",
            "assignment_type",
            "schedule",
            "schedule_name",
            "schedule_code",
            "is_published",
            "notes",
            "revision_number",
            "change_log",
            "updated_by",
            "updated_by_username",
            "created_at",
            "updated_at",
        ]


class WeeklyShiftPlanSerializer(serializers.ModelSerializer):
    unit_name = serializers.CharField(source="organizational_unit.name", read_only=True)
    unit_code = serializers.CharField(source="organizational_unit.code", read_only=True)
    created_by_username = serializers.CharField(source="created_by.username", read_only=True, default=None)
    published_by_username = serializers.CharField(source="published_by.username", read_only=True, default=None)
    assignment_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = WeeklyShiftPlan
        fields = [
            "id",
            "organizational_unit",
            "unit_name",
            "unit_code",
            "week_start_date",
            "week_end_date",
            "status",
            "revision_number",
            "notes",
            "revision_history",
            "created_by",
            "created_by_username",
            "published_by",
            "published_by_username",
            "published_at",
            "assignment_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["week_end_date", "revision_number", "revision_history", "created_by", "published_by", "published_at"]


class PublicHolidaySerializer(serializers.ModelSerializer):
    office_name = serializers.CharField(source="office.name", read_only=True, default="All Offices (National)")

    class Meta:
        model = PublicHoliday
        fields = [
            "id",
            "name",
            "holiday_date",
            "office",
            "office_name",
            "is_recurring_annual",
            "description",
            "created_at",
        ]
