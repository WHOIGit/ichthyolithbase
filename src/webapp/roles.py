"""What page scripts need to know about the current user."""


def user_info(user) -> dict:
    if not user.is_authenticated:
        return {"username": None, "staff": False, "superuser": False}
    return {
        "username": user.get_username(),
        "staff": user.is_staff,
        "superuser": user.is_superuser,
    }
