import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command

from accounts.models import ApiToken

User = get_user_model()


@pytest.mark.django_db
def test_api_token_issue_and_lookup():
    user = User.objects.create_user(username="alice", password="password123!")
    token, key = ApiToken.issue(user, "cli")

    assert ApiToken.lookup(key) == token
    assert ApiToken.lookup("wrong-key") is None


@pytest.mark.django_db
def test_ensure_superuser_is_idempotent(monkeypatch):
    monkeypatch.setenv("DJANGO_SUPERUSER_USERNAME", "admin")
    monkeypatch.setenv("DJANGO_SUPERUSER_EMAIL", "admin@example.org")
    monkeypatch.setenv("DJANGO_SUPERUSER_PASSWORD", "super-secret-pass-123")

    call_command("ensure_superuser")
    call_command("ensure_superuser")

    assert User.objects.filter(username="admin", is_superuser=True).count() == 1
