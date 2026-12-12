from django.conf import settings
from django.contrib.auth.backends import ModelBackend
from allauth.account.auth_backends import AuthenticationBackend


def _can_authenticate(user):
    if user.is_superuser:
        # Preserve access for administrators created through trusted CLI commands.
        return True
    if settings.ACCOUNT_EMAIL_VERIFICATION != "mandatory":
        return True
    if not user.email:
        return False

    from allauth.account.models import EmailAddress

    return EmailAddress.objects.filter(
        user=user,
        email__iexact=user.email,
        verified=True,
    ).exists()


class VerifiedEmailModelBackend(ModelBackend):
    def authenticate(self, request, username=None, password=None, **kwargs):
        user = super().authenticate(
            request,
            username=username,
            password=password,
            **kwargs,
        )
        return user if user is None or _can_authenticate(user) else None


class VerifiedEmailAuthenticationBackend(AuthenticationBackend):
    def authenticate(self, request, **credentials):
        user = super().authenticate(request, **credentials)
        return user if user is None or _can_authenticate(user) else None
