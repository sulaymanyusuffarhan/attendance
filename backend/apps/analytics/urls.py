from django.urls import path

from .views import AnalyticsOverviewView, GenerateInstitutionalReportView, ReportCatalogView

urlpatterns = [
    path("overview/", AnalyticsOverviewView.as_view(), name="analytics-overview"),
    path("reports/catalog/", ReportCatalogView.as_view(), name="report-catalog"),
    path("reports/generate/", GenerateInstitutionalReportView.as_view(), name="report-generate"),
]
