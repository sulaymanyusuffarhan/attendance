from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    AuditLogViewSet,
    NotificationViewSet,
    OfficeViewSet,
    RoleViewSet,
    SystemSettingViewSet,
    UserManagementViewSet,
)

router = DefaultRouter()
router.register("offices", OfficeViewSet, basename="offices")
router.register("users", UserManagementViewSet, basename="users")
router.register("roles", RoleViewSet, basename="roles")
router.register("settings", SystemSettingViewSet, basename="settings")
router.register("notifications", NotificationViewSet, basename="notifications")
router.register("audit-logs", AuditLogViewSet, basename="audit-logs")

urlpatterns = [
    path("", include(router.urls)),
]
