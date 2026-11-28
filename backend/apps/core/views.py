"""
Authentication, MFA, User & Role Management, Offices, System Settings, Notifications, Audit Trail, and Backup views.
"""
import json
from io import StringIO

from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.management import call_command
from django.db.models import Count
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from .authentication import issue_tokens_for_user
from .models import (
    AuditLog,
    Notification,
    Office,
    Role,
    SystemPermission,
    SystemSetting,
    User,
    UserRole,
    generate_temporary_password,
    generate_totp_secret,
    verify_totp_code,
)
from .permissions import ActiveChangedPasswordPermission, assert_has_permission, make_permission_class
from .serializers import (
    AuditLogSerializer,
    NotificationSerializer,
    OfficeSerializer,
    RoleSerializer,
    SystemPermissionSerializer,
    SystemSettingSerializer,
    UserProfileSerializer,
    UserRoleSerializer,
)
from .services import notify_users, record_audit


class LoginThrottle(ScopedRateThrottle):
    scope = "login"


class LoginView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [LoginThrottle]

    def post(self, request):
        raw_username = (request.data.get("username") or "").strip().lower()
        password = request.data.get("password") or ""
        mfa_code = (request.data.get("mfa_code") or "").strip()

        if not raw_username or not password:
            return Response(
                {"detail": "Username and password are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user_obj = User.objects.filter(username__iexact=raw_username).first()
        if user_obj and user_obj.is_locked():
            record_audit(
                actor=user_obj,
                actor_username=raw_username,
                action="LOGIN_BLOCKED_LOCKED",
                module="AUTH",
                request=request,
                remarks="Attempted sign-in while account locked.",
            )
            return Response(
                {
                    "detail": "Account is temporarily locked due to repeated failed sign-in attempts. Please try again later or contact System Administration.",
                    "locked_until": user_obj.locked_until,
                },
                status=status.HTTP_423_LOCKED,
            )

        if user_obj and not user_obj.is_active:
            record_audit(
                actor=user_obj,
                actor_username=raw_username,
                action="LOGIN_BLOCKED_INACTIVE",
                module="AUTH",
                request=request,
            )
            return Response(
                {"detail": "Account is deactivated. Contact HR or System Administration."},
                status=status.HTTP_403_FORBIDDEN,
            )

        authenticated = authenticate(request=request, username=raw_username, password=password)
        if authenticated is None:
            if user_obj:
                user_obj.record_failed_login()
            record_audit(
                actor=user_obj,
                actor_username=raw_username,
                action="LOGIN_FAILED",
                module="AUTH",
                request=request,
            )
            return Response(
                {"detail": "Invalid username or password."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        if authenticated.mfa_enabled:
            if not mfa_code:
                return Response(
                    {"detail": "Multi-factor authentication code required.", "mfa_required": True},
                    status=status.HTTP_202_ACCEPTED,
                )
            if not verify_totp_code(authenticated.mfa_secret, mfa_code):
                authenticated.record_failed_login()
                record_audit(
                    actor=authenticated,
                    action="LOGIN_MFA_FAILED",
                    module="AUTH",
                    request=request,
                )
                return Response(
                    {"detail": "Invalid MFA verification code."},
                    status=status.HTTP_401_UNAUTHORIZED,
                )

        authenticated.reset_failed_logins()
        authenticated.last_login = timezone.now()
        authenticated.save(update_fields=["last_login"])

        tokens = issue_tokens_for_user(authenticated)
        record_audit(
            actor=authenticated,
            action="LOGIN_SUCCESS",
            module="AUTH",
            request=request,
            after_state={"must_change_password": authenticated.must_change_password},
        )
        return Response(
            {
                **tokens,
                "user": UserProfileSerializer(authenticated).data,
            }
        )


class RefreshTokenView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        raw_refresh = request.data.get("refresh")
        if not raw_refresh:
            return Response({"detail": "Refresh token required."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            refresh = RefreshToken(raw_refresh)
            user_id = refresh.get("user_id")
            user = User.objects.filter(pk=user_id, is_active=True).first()
            if not user or refresh.get("sv") != user.session_version:
                return Response({"detail": "Session expired."}, status=status.HTTP_401_UNAUTHORIZED)
            tokens = issue_tokens_for_user(user)
            return Response(tokens)
        except Exception:
            return Response({"detail": "Invalid or expired refresh token."}, status=status.HTTP_401_UNAUTHORIZED)


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user: User = request.user
        invalidate_all = bool(request.data.get("all_sessions", False))
        if invalidate_all:
            user.session_version += 1
            user.save(update_fields=["session_version", "updated_at"])
        raw_refresh = request.data.get("refresh")
        if raw_refresh:
            try:
                RefreshToken(raw_refresh).blacklist()
            except Exception:
                pass
        record_audit(actor=user, action="LOGOUT", module="AUTH", request=request)
        return Response({"detail": "Signed out successfully."})


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(UserProfileSerializer(request.user).data)


class ChangePasswordView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user: User = request.user
        current_password = request.data.get("current_password") or ""
        new_password = request.data.get("new_password") or ""

        if not user.check_password(current_password):
            return Response(
                {"detail": "Current password is incorrect."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if current_password == new_password:
            return Response(
                {"detail": "New password must be different from your current/temporary password."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            validate_password(new_password, user=user)
        except DjangoValidationError as exc:
            return Response({"detail": " ".join(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)

        user.set_password(new_password)
        user.must_change_password = False
        user.password_changed_at = timezone.now()
        user.session_version += 1
        user.save(
            update_fields=[
                "password",
                "must_change_password",
                "password_changed_at",
                "session_version",
                "updated_at",
            ]
        )
        tokens = issue_tokens_for_user(user)
        record_audit(actor=user, action="PASSWORD_CHANGED", module="AUTH", request=request)
        return Response(
            {
                "detail": "Password updated successfully.",
                **tokens,
                "user": UserProfileSerializer(user).data,
            }
        )


class MFASetupView(APIView):
    permission_classes = [ActiveChangedPasswordPermission]

    def post(self, request):
        user: User = request.user
        action_name = request.data.get("action", "generate")
        if action_name == "generate":
            secret = generate_totp_secret()
            user.mfa_secret = secret
            user.save(update_fields=["mfa_secret", "updated_at"])
            otpauth_uri = f"otpauth://totp/TBC-AIHRMS:{user.username}?secret={secret}&issuer=TBC-AIHRMS"
            return Response({"secret": secret, "otpauth_uri": otpauth_uri})
        elif action_name == "enable":
            code = (request.data.get("code") or "").strip()
            if not verify_totp_code(user.mfa_secret, code):
                return Response({"detail": "Invalid 6-digit verification code."}, status=status.HTTP_400_BAD_REQUEST)
            user.mfa_enabled = True
            user.save(update_fields=["mfa_enabled", "updated_at"])
            record_audit(actor=request.user, action="MFA_ENABLED", module="AUTH", request=request)
            return Response({"detail": "MFA enabled.", "mfa_enabled": True})
        elif action_name == "disable":
            user.mfa_enabled = False
            user.mfa_secret = ""
            user.save(update_fields=["mfa_enabled", "mfa_secret", "updated_at"])
            record_audit(actor=request.user, action="MFA_DISABLED", module="AUTH", request=request)
            return Response({"detail": "MFA disabled.", "mfa_enabled": False})
        return Response({"detail": "Unsupported MFA action."}, status=status.HTTP_400_BAD_REQUEST)


class OfficeViewSet(viewsets.ModelViewSet):
    serializer_class = OfficeSerializer
    permission_classes = [ActiveChangedPasswordPermission]
    search_fields = ["code", "name", "city", "region"]

    def get_queryset(self):
        return Office.objects.annotate(employee_count=Count("employees")).order_by("name")

    def perform_create(self, serializer):
        assert_has_permission(self.request.user, ["system.configure", "org.manage_official_structure"])
        office = serializer.save()
        record_audit(
            actor=self.request.user,
            action="OFFICE_CREATED",
            module="ORGANIZATION",
            target_type="Office",
            target_id=office.id,
            request=self.request,
            after_state={"code": office.code, "name": office.name},
        )

    def perform_update(self, serializer):
        assert_has_permission(self.request.user, ["system.configure", "org.manage_official_structure"])
        office = serializer.save()
        record_audit(
            actor=self.request.user,
            action="OFFICE_UPDATED",
            module="ORGANIZATION",
            target_type="Office",
            target_id=office.id,
            request=self.request,
            after_state={"code": office.code, "name": office.name, "is_active": office.is_active},
        )


class UserManagementViewSet(viewsets.ModelViewSet):
    serializer_class = UserProfileSerializer
    permission_classes = [make_permission_class("users.manage")]
    search_fields = ["username", "full_name", "email"]
    filterset_fields = ["is_active", "must_change_password", "mfa_enabled"]

    def get_queryset(self):
        return User.objects.prefetch_related("user_roles__role", "user_roles__organizational_unit").order_by("username")

    @action(detail=True, methods=["post"], url_path="reset-password")
    def reset_password(self, request, pk=None):
        target_user: User = self.get_object()
        temp_password = generate_temporary_password()
        target_user.set_password(temp_password)
        target_user.must_change_password = True
        target_user.session_version += 1
        target_user.failed_login_attempts = 0
        target_user.locked_until = None
        target_user.save(
            update_fields=[
                "password",
                "must_change_password",
                "session_version",
                "failed_login_attempts",
                "locked_until",
                "updated_at",
            ]
        )
        record_audit(
            actor=request.user,
            action="USER_PASSWORD_RESET",
            module="USERS",
            target_type="User",
            target_id=target_user.id,
            request=request,
            remarks="Temporary one-time password issued; forced change on next login.",
        )
        notify_users(
            [target_user],
            title="Account Password Reset",
            message="Your account password was reset by System Administration. You will be required to set a new password upon sign-in.",
            category="SECURITY",
        )
        return Response(
            {
                "username": target_user.username,
                "temporary_password": temp_password,
                "must_change_password": True,
                "notice": "Provide this one-time temporary password securely to the employee. It is never stored in plaintext and cannot be viewed again.",
            }
        )

    @action(detail=True, methods=["post"], url_path="toggle-active")
    def toggle_active(self, request, pk=None):
        target_user: User = self.get_object()
        if target_user.id == request.user.id:
            return Response({"detail": "You cannot deactivate your own active account."}, status=status.HTTP_400_BAD_REQUEST)
        target_user.is_active = not target_user.is_active
        target_user.session_version += 1
        target_user.save(update_fields=["is_active", "session_version", "updated_at"])
        record_audit(
            actor=request.user,
            action="USER_ACTIVATED" if target_user.is_active else "USER_DEACTIVATED",
            module="USERS",
            target_type="User",
            target_id=target_user.id,
            request=request,
            after_state={"is_active": target_user.is_active},
        )
        return Response(UserProfileSerializer(target_user).data)

    @action(detail=True, methods=["post"], url_path="assign-role")
    def assign_role(self, request, pk=None):
        target_user: User = self.get_object()
        role_code = request.data.get("role_code")
        unit_id = request.data.get("organizational_unit") or None
        office_id = request.data.get("office") or None
        role = Role.objects.filter(code=role_code).first()
        if not role:
            return Response({"detail": "Invalid role code."}, status=status.HTTP_400_BAD_REQUEST)
        if role.requires_org_scope and not unit_id:
            return Response(
                {"detail": f"Role '{role.name}' requires an organizational unit scope."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        ur, _ = UserRole.objects.update_or_create(
            user=target_user,
            role=role,
            organizational_unit_id=unit_id,
            office_id=office_id,
            defaults={"is_active": True, "assigned_by": request.user},
        )
        record_audit(
            actor=request.user,
            action="ROLE_ASSIGNED",
            module="USERS",
            target_type="UserRole",
            target_id=ur.id,
            request=request,
            after_state={
                "username": target_user.username,
                "role": role.code,
                "organizational_unit": unit_id,
                "office": office_id,
            },
        )
        return Response(UserRoleSerializer(ur).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="revoke-role")
    def revoke_role(self, request, pk=None):
        target_user: User = self.get_object()
        user_role_id = request.data.get("user_role_id")
        ur = UserRole.objects.filter(pk=user_role_id, user=target_user).first()
        if not ur:
            return Response({"detail": "Role assignment not found."}, status=status.HTTP_404_NOT_FOUND)
        ur.is_active = False
        ur.effective_to = timezone.localdate()
        ur.save(update_fields=["is_active", "effective_to"])
        record_audit(
            actor=request.user,
            action="ROLE_REVOKED",
            module="USERS",
            target_type="UserRole",
            target_id=ur.id,
            request=request,
            after_state={"username": target_user.username, "role": ur.role.code},
        )
        return Response({"detail": "Role revoked."})


class RoleViewSet(viewsets.ModelViewSet):
    queryset = Role.objects.prefetch_related("permissions").all()
    serializer_class = RoleSerializer
    permission_classes = [ActiveChangedPasswordPermission]

    def perform_create(self, serializer):
        assert_has_permission(self.request.user, ["users.manage", "system.configure"])
        role = serializer.save()
        record_audit(actor=self.request.user, action="ROLE_CREATED", module="USERS", target_type="Role", target_id=role.id, request=self.request)

    def perform_update(self, serializer):
        assert_has_permission(self.request.user, ["users.manage", "system.configure"])
        role = serializer.save()
        record_audit(actor=self.request.user, action="ROLE_UPDATED", module="USERS", target_type="Role", target_id=role.id, request=self.request)

    @action(detail=False, methods=["get"], url_path="permissions")
    def list_permissions(self, request):
        return Response(SystemPermissionSerializer(SystemPermission.objects.all(), many=True).data)


class SystemSettingViewSet(viewsets.ModelViewSet):
    queryset = SystemSetting.objects.all()
    serializer_class = SystemSettingSerializer
    permission_classes = [ActiveChangedPasswordPermission]

    def perform_create(self, serializer):
        assert_has_permission(self.request.user, ["system.configure"])
        setting = serializer.save(updated_by=self.request.user)
        record_audit(
            actor=self.request.user,
            action="SETTING_CREATED",
            module="SYSTEM",
            target_type="SystemSetting",
            target_id=setting.key,
            request=self.request,
            after_state=setting.value,
        )

    def perform_update(self, serializer):
        assert_has_permission(self.request.user, ["system.configure"])
        before = dict(serializer.instance.value) if isinstance(serializer.instance.value, dict) else serializer.instance.value
        setting = serializer.save(updated_by=self.request.user)
        record_audit(
            actor=self.request.user,
            action="SETTING_UPDATED",
            module="SYSTEM",
            target_type="SystemSetting",
            target_id=setting.key,
            request=self.request,
            before_state={"value": before},
            after_state={"value": setting.value},
        )

    @action(detail=False, methods=["post"], url_path="export-backup")
    def export_backup(self, request):
        assert_has_permission(request.user, ["system.configure"])
        buf = StringIO()
        call_command(
            "dumpdata",
            "core.Office",
            "core.SystemSetting",
            "organization",
            "schedules",
            "operations",
            indent=2,
            stdout=buf,
        )
        record_audit(
            actor=request.user,
            action="DATABASE_BACKUP_EXPORTED",
            module="SYSTEM",
            request=request,
            remarks="System configuration & operational metadata backup exported.",
        )
        payload = buf.getvalue()
        resp = HttpResponse(payload, content_type="application/json")
        ts = timezone.now().strftime("%Y%m%d_%H%M%S")
        resp["Content-Disposition"] = f'attachment; filename="tbc_aihrms_backup_{ts}.json"'
        return resp


class NotificationViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = NotificationSerializer
    permission_classes = [ActiveChangedPasswordPermission]
    filterset_fields = ["is_read", "category"]

    def get_queryset(self):
        return Notification.objects.filter(recipient=self.request.user)

    @action(detail=True, methods=["post"], url_path="mark-read")
    def mark_read(self, request, pk=None):
        notif = self.get_object()
        notif.is_read = True
        notif.read_at = timezone.now()
        notif.save(update_fields=["is_read", "read_at"])
        return Response(NotificationSerializer(notif).data)

    @action(detail=False, methods=["post"], url_path="mark-all-read")
    def mark_all_read(self, request):
        Notification.objects.filter(recipient=request.user, is_read=False).update(
            is_read=True,
            read_at=timezone.now(),
        )
        return Response({"detail": "All notifications marked as read."})


class AuditLogViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = AuditLog.objects.all()
    serializer_class = AuditLogSerializer
    permission_classes = [make_permission_class("audit.view")]
    filterset_fields = ["module", "action", "target_type"]
    search_fields = ["actor_username", "action", "module", "target_id", "remarks"]
