from django.http import JsonResponse


class FirstLoginPasswordChangeMiddleware:
    """
    Blocks access to operational endpoints until a user with must_change_password=True
    updates their temporary password. Note: JWT auth occurs inside DRF views, so we also
    enforce this inside our base DRF permission checks; this middleware covers session-authenticated requests.
    """

    EXEMPT_PREFIXES = (
        "/api/health/",
        "/api/auth/login/",
        "/api/auth/refresh/",
        "/api/auth/logout/",
        "/api/auth/me/",
        "/api/auth/change-password/",
        "/admin/",
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if (
            user
            and user.is_authenticated
            and getattr(user, "must_change_password", False)
            and request.path.startswith("/api/")
            and not any(request.path.startswith(prefix) for prefix in self.EXEMPT_PREFIXES)
        ):
            return JsonResponse(
                {
                    "detail": "You must change your temporary password before accessing the system.",
                    "code": "PASSWORD_CHANGE_REQUIRED",
                },
                status=403,
            )
        return self.get_response(request)
