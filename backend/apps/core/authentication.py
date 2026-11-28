from rest_framework import exceptions
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.tokens import RefreshToken


class EnforcedSessionJWTAuthentication(JWTAuthentication):
    """
    Validates JWT tokens and enforces server-side session_version revocation and active status.
    """

    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        if not user.is_active:
            raise exceptions.AuthenticationFailed("User account is deactivated.", code="user_inactive")
        if user.is_locked():
            raise exceptions.AuthenticationFailed("Account is temporarily locked.", code="account_locked")
        token_sv = validated_token.get("sv")
        if token_sv is not None and token_sv != user.session_version:
            raise exceptions.AuthenticationFailed(
                "Session has expired or been invalidated. Please sign in again.",
                code="session_invalidated",
            )
        return user


def issue_tokens_for_user(user) -> dict:
    refresh = RefreshToken.for_user(user)
    refresh["sv"] = user.session_version
    refresh.access_token["sv"] = user.session_version
    refresh.access_token["username"] = user.username
    return {
        "access": str(refresh.access_token),
        "refresh": str(refresh),
    }
