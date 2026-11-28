from rest_framework import serializers

from .models import AuditLog, Notification, Office, Role, SystemPermission, SystemSetting, User, UserRole


class OfficeSerializer(serializers.ModelSerializer):
    employee_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Office
        fields = [
            "id",
            "code",
            "name",
            "city",
            "region",
            "address",
            "device_identifiers",
            "is_active",
            "employee_count",
            "created_at",
            "updated_at",
        ]


class SystemPermissionSerializer(serializers.ModelSerializer):
    class Meta:
        model = SystemPermission
        fields = ["id", "code", "name", "module", "description"]


class RoleSerializer(serializers.ModelSerializer):
    permissions = SystemPermissionSerializer(many=True, read_only=True)
    permission_codes = serializers.ListField(
        child=serializers.CharField(),
        write_only=True,
        required=False,
    )

    class Meta:
        model = Role
        fields = [
            "id",
            "code",
            "name",
            "description",
            "is_system_role",
            "requires_org_scope",
            "permissions",
            "permission_codes",
        ]

    def update(self, instance, validated_data):
        perm_codes = validated_data.pop("permission_codes", None)
        instance = super().update(instance, validated_data)
        if perm_codes is not None:
            perms = SystemPermission.objects.filter(code__in=perm_codes)
            instance.permissions.set(perms)
        return instance


class UserRoleSerializer(serializers.ModelSerializer):
    role_code = serializers.CharField(source="role.code", read_only=True)
    role_name = serializers.CharField(source="role.name", read_only=True)
    unit_name = serializers.CharField(source="organizational_unit.name", read_only=True, default=None)
    office_name = serializers.CharField(source="office.name", read_only=True, default=None)

    class Meta:
        model = UserRole
        fields = [
            "id",
            "user",
            "role",
            "role_code",
            "role_name",
            "organizational_unit",
            "unit_name",
            "office",
            "office_name",
            "effective_from",
            "effective_to",
            "is_active",
            "created_at",
        ]


class UserProfileSerializer(serializers.ModelSerializer):
    roles = serializers.SerializerMethodField()
    permissions = serializers.SerializerMethodField()
    employee_id = serializers.SerializerMethodField()
    personnel_no = serializers.SerializerMethodField()
    office_name = serializers.SerializerMethodField()
    unit_name = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "email",
            "full_name",
            "is_active",
            "must_change_password",
            "mfa_enabled",
            "password_changed_at",
            "last_login",
            "roles",
            "permissions",
            "employee_id",
            "personnel_no",
            "office_name",
            "unit_name",
            "created_at",
        ]

    def get_roles(self, obj: User):
        return UserRoleSerializer(obj.active_role_assignments(), many=True).data

    def get_permissions(self, obj: User):
        return sorted(obj.permission_codes())

    def get_employee_id(self, obj: User):
        emp = getattr(obj, "employee_profile", None)
        return emp.id if emp else None

    def get_personnel_no(self, obj: User):
        emp = getattr(obj, "employee_profile", None)
        return emp.personnel_no if emp else None

    def get_office_name(self, obj: User):
        emp = getattr(obj, "employee_profile", None)
        return emp.office.name if (emp and emp.office_id) else None

    def get_unit_name(self, obj: User):
        emp = getattr(obj, "employee_profile", None)
        return emp.primary_unit.name if (emp and emp.primary_unit_id) else None


class SystemSettingSerializer(serializers.ModelSerializer):
    class Meta:
        model = SystemSetting
        fields = ["id", "key", "value", "category", "description", "is_editable", "updated_at"]


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = [
            "id",
            "title",
            "message",
            "category",
            "link_path",
            "is_read",
            "read_at",
            "email_sent",
            "created_at",
        ]


class AuditLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditLog
        fields = [
            "id",
            "actor",
            "actor_username",
            "action",
            "module",
            "target_type",
            "target_id",
            "ip_address",
            "user_agent",
            "before_state",
            "after_state",
            "remarks",
            "created_at",
        ]
