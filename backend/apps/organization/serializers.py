from rest_framework import serializers

from .models import (
    DepartmentAlias,
    Employee,
    EmployeeAssignment,
    OrganizationalPosition,
    OrganizationalRelationship,
    OrganizationalUnit,
)


class OrganizationalUnitSerializer(serializers.ModelSerializer):
    parent_name = serializers.CharField(source="parent.name", read_only=True, default=None)
    head_employee_name = serializers.CharField(source="head_employee.full_name", read_only=True, default=None)
    head_personnel_no = serializers.CharField(source="head_employee.personnel_no", read_only=True, default=None)
    default_office_name = serializers.CharField(source="default_office.name", read_only=True, default=None)
    direct_employee_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = OrganizationalUnit
        fields = [
            "id",
            "code",
            "name",
            "unit_type",
            "parent",
            "parent_name",
            "is_official_organogram",
            "head_employee",
            "head_employee_name",
            "head_personnel_no",
            "default_office",
            "default_office_name",
            "description",
            "effective_from",
            "effective_to",
            "is_archived",
            "direct_employee_count",
            "created_at",
            "updated_at",
        ]


class OrganizationalPositionSerializer(serializers.ModelSerializer):
    unit_name = serializers.CharField(source="organizational_unit.name", read_only=True)

    class Meta:
        model = OrganizationalPosition
        fields = [
            "id",
            "code",
            "title",
            "organizational_unit",
            "unit_name",
            "is_leadership",
            "grade",
            "is_active",
            "created_at",
        ]


class OrganizationalRelationshipSerializer(serializers.ModelSerializer):
    parent_unit_name = serializers.CharField(source="parent_unit.name", read_only=True)
    child_unit_name = serializers.CharField(source="child_unit.name", read_only=True)

    class Meta:
        model = OrganizationalRelationship
        fields = [
            "id",
            "parent_unit",
            "parent_unit_name",
            "child_unit",
            "child_unit_name",
            "relationship_type",
            "effective_from",
            "effective_to",
            "notes",
        ]


class EmployeeAssignmentSerializer(serializers.ModelSerializer):
    office_name = serializers.CharField(source="office.name", read_only=True)
    unit_name = serializers.CharField(source="organizational_unit.name", read_only=True)
    unit_type = serializers.CharField(source="organizational_unit.unit_type", read_only=True)
    manager_name = serializers.CharField(source="reporting_manager.full_name", read_only=True, default=None)

    class Meta:
        model = EmployeeAssignment
        fields = [
            "id",
            "employee",
            "office",
            "office_name",
            "organizational_unit",
            "unit_name",
            "unit_type",
            "position",
            "job_title",
            "reporting_manager",
            "manager_name",
            "effective_from",
            "effective_to",
            "is_primary",
            "change_reason",
            "created_at",
        ]


class EmployeeSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True, default=None)
    office_name = serializers.CharField(source="office.name", read_only=True)
    office_code = serializers.CharField(source="office.code", read_only=True)
    primary_unit_name = serializers.CharField(source="primary_unit.name", read_only=True)
    primary_unit_type = serializers.CharField(source="primary_unit.unit_type", read_only=True)
    directorate_name = serializers.CharField(source="directorate.name", read_only=True, default=None)
    section_name = serializers.CharField(source="section.name", read_only=True, default=None)
    subsection_name = serializers.CharField(source="subsection.name", read_only=True, default=None)
    reporting_manager_name = serializers.CharField(source="reporting_manager.full_name", read_only=True, default=None)
    default_schedule_name = serializers.CharField(source="default_schedule.name", read_only=True, default=None)
    default_schedule_code = serializers.CharField(source="default_schedule.code", read_only=True, default=None)
    is_sample_demo = serializers.SerializerMethodField()

    def get_is_sample_demo(self, obj: Employee) -> bool:
        return bool(obj.official_email and obj.official_email.lower().endswith("@dev.tbc.local"))

    class Meta:
        model = Employee
        fields = [
            "id",
            "personnel_no",
            "user",
            "username",
            "first_name",
            "middle_name",
            "surname",
            "full_name",
            "official_email",
            "phone_number",
            "office",
            "office_name",
            "office_code",
            "primary_unit",
            "primary_unit_name",
            "primary_unit_type",
            "directorate",
            "directorate_name",
            "section",
            "section_name",
            "subsection",
            "subsection_name",
            "job_title",
            "position",
            "reporting_manager",
            "reporting_manager_name",
            "employment_status",
            "default_schedule",
            "default_schedule_name",
            "default_schedule_code",
            "assignment_effective_date",
            "is_sample_demo",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["full_name", "user", "directorate", "section", "subsection"]


class DepartmentAliasSerializer(serializers.ModelSerializer):
    unit_name = serializers.CharField(source="organizational_unit.name", read_only=True, default=None)
    unit_code = serializers.CharField(source="organizational_unit.code", read_only=True, default=None)
    default_office_name = serializers.CharField(source="default_office.name", read_only=True, default=None)
    confirmed_by_username = serializers.CharField(source="confirmed_by.username", read_only=True, default=None)

    class Meta:
        model = DepartmentAlias
        fields = [
            "id",
            "source_label",
            "organizational_unit",
            "unit_name",
            "unit_code",
            "default_office",
            "default_office_name",
            "status",
            "notes",
            "mapping_history",
            "confirmed_by",
            "confirmed_by_username",
            "confirmed_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["confirmed_by", "confirmed_at", "mapping_history"]
