import hashlib
import secrets

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone


class User(AbstractUser):
    """Project user model.

    Identical to Django's default for now. Defining it from the start means
    fields can be added later without swapping AUTH_USER_MODEL mid-project.
    """


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def new_key() -> tuple[str, str]:
    """(key, hash) for a new token."""
    key = secrets.token_urlsafe(32)
    return key, hash_key(key)


class ApiToken(models.Model):
    """A script's credential, sent as `Authorization: Token <key>`.

    Only the key's hash is stored; the key itself is shown once, when the token
    is created. A token acts as its user, with that user's permissions.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="api_tokens"
    )
    name = models.CharField(max_length=100, help_text="What the token is for, e.g. the script.")
    key_hash = models.CharField(max_length=64, unique=True, editable=False)
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    last_used_at = models.DateTimeField(null=True, blank=True, editable=False)
    revoked_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.user} / {self.name}"

    @classmethod
    def issue(cls, user, name: str) -> tuple[ApiToken, str]:
        """Create a token. Returns (token, key); the key can't be recovered later."""
        key, key_hash = new_key()
        return cls.objects.create(user=user, name=name, key_hash=key_hash), key

    @classmethod
    def lookup(cls, key: str) -> ApiToken | None:
        """The live token for a key, or None if unknown or revoked."""
        return (
            cls.objects.select_related("user")
            .filter(key_hash=hash_key(key), revoked_at__isnull=True, user__is_active=True)
            .first()
        )
