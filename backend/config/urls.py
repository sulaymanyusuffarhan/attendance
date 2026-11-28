from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path


def health_check(_request):
    return JsonResponse(
        {
            "status": "healthy",
            "system": "TBC Attendance Intelligence & HR Monitoring System (TBC-AIHRMS)",
            "institution": "Tanzania Broadcasting Corporation (TBC)",
            "version": "1.0.0",
        }
    )


urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/health/", health_check, name="health-check"),
    path("api/auth/", include("apps.core.urls_auth")),
    path("api/core/", include("apps.core.urls")),
    path("api/organization/", include("apps.organization.urls")),
    path("api/schedules/", include("apps.schedules.urls")),
    path("api/biometrics/", include("apps.biometrics.urls")),
    path("api/operations/", include("apps.operations.urls")),
    path("api/analytics/", include("apps.analytics.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
