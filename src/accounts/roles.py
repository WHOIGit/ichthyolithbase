"""Access-control exceptions and helpers.

Browsing canonical data is open to viewers; pipeline operations (starting
Prefect flows, managing inbox/models) require an authenticated operator/staff
user. Fine-grained roles can be expanded here as requirements solidify.
"""


class NotAuthenticated(Exception):
    """No logged-in user or valid token: 401."""


class Forbidden(Exception):
    """Logged in, but lacks required permission: 403."""


def require_login(user):
    if not user.is_authenticated:
        raise NotAuthenticated("Log in or send an API token.")


def require_staff(user):
    require_login(user)
    if not (user.is_staff or user.is_superuser):
        raise Forbidden("This action requires pipeline operator access.")


def require_superuser(user):
    require_login(user)
    if not user.is_superuser:
        raise Forbidden("Only site admins may do this.")
