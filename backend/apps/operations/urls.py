from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    AttendanceAnomalyViewSet,
    AttendanceDailySummaryViewSet,
    AttendanceExceptionRequestViewSet,
    AttendanceReviewViewSet,
    EmployeeAttendanceProfileView,
    LeaveRecordViewSet,
    OfficialDutyViewSet,
)

router = DefaultRouter()
router.register("official-duties", OfficialDutyViewSet, basename="official-duties")
router.register("leaves", LeaveRecordViewSet, basename="leaves")
router.register("exceptions", AttendanceExceptionRequestViewSet, basename="exceptions")
router.register("daily-summaries", AttendanceDailySummaryViewSet, basename="daily-summaries")
router.register("anomalies", AttendanceAnomalyViewSet, basename="anomalies")
router.register("reviews", AttendanceReviewViewSet, basename="reviews")

urlpatterns = [
    path("employee-profile/", EmployeeAttendanceProfileView.as_view(), name="my-attendance-profile"),
    path("employee-profile/<int:employee_id>/", EmployeeAttendanceProfileView.as_view(), name="employee-attendance-profile"),
    path("", include(router.urls)),
]
