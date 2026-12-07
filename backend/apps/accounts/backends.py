from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend

User = get_user_model()


class EmailInsensitiveBackend(ModelBackend):
    """Authenticate users by email (case-insensitive)."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        identifier = (username or kwargs.get('email') or '').strip()
        if not identifier or not password:
            return None

        user = User.objects.filter(email__iexact=identifier).order_by('id').first()
        if user and user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
