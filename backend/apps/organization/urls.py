from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    DepartmentAliasViewSet,
    EmployeeViewSet,
    OrganizationalPositionViewSet,
    OrganizationalUnitViewSet,
)

router = DefaultRouter()
router.register("units", OrganizationalUnitViewSet, basename="org-units")
router.register("positions", OrganizationalPositionViewSet, basename="org-positions")
router.register("employees", EmployeeViewSet, basename="employees")
router.register("department-aliases", DepartmentAliasViewSet, basename="department-aliases")

urlpatterns = [
    path("", include(router.urls)),
]
