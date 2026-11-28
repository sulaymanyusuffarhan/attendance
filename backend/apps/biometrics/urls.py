from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    ExtractedAttendanceRecordViewSet,
    RawPunchTransactionViewSet,
    UploadedReportViewSet,
)

router = DefaultRouter()
router.register("reports", UploadedReportViewSet, basename="uploaded-reports")
router.register("extracted-records", ExtractedAttendanceRecordViewSet, basename="extracted-records")
router.register("raw-transactions", RawPunchTransactionViewSet, basename="raw-transactions")

urlpatterns = [
    path("", include(router.urls)),
]
