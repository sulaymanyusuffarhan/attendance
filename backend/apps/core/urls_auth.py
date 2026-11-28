from django.urls import path

from .views import ChangePasswordView, LoginView, LogoutView, MeView, MFASetupView, RefreshTokenView

urlpatterns = [
    path("login/", LoginView.as_view(), name="auth-login"),
    path("refresh/", RefreshTokenView.as_view(), name="auth-refresh"),
    path("logout/", LogoutView.as_view(), name="auth-logout"),
    path("me/", MeView.as_view(), name="auth-me"),
    path("change-password/", ChangePasswordView.as_view(), name="auth-change-password"),
    path("mfa/", MFASetupView.as_view(), name="auth-mfa"),
]
