from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    PublicHolidayViewSet,
    ScheduleAssignmentViewSet,
    WeeklyShiftAssignmentViewSet,
    WeeklyShiftPlanViewSet,
    WorkScheduleViewSet,
)

router = DefaultRouter()
router.register("templates", WorkScheduleViewSet, basename="schedule-templates")
router.register("employee-assignments", ScheduleAssignmentViewSet, basename="schedule-assignments")
router.register("weekly-plans", WeeklyShiftPlanViewSet, basename="weekly-shift-plans")
router.register("weekly-assignments", WeeklyShiftAssignmentViewSet, basename="weekly-shift-assignments")
router.register("holidays", PublicHolidayViewSet, basename="holidays")

urlpatterns = [
    path("", include(router.urls)),
]
