"""Доступ к панели правления: сотрудники и роли жителей."""
from functools import wraps

from django.contrib.auth.views import redirect_to_login


DESK_ROLES = ("activist", "chairman", "uk")


def can_use_desk(user) -> bool:
    """Сотрудник или житель с ролью активиста/председателя/УК."""
    if not getattr(user, "is_authenticated", False):
        return False
    if user.is_staff:
        return True

    person = getattr(user, "person", None)
    return bool(person and person.is_active and person.role in DESK_ROLES)


def desk_required(view):
    """Пускать в панель правления сотрудников и доверенных жителей."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if can_use_desk(request.user):
            return view(request, *args, **kwargs)
        return redirect_to_login(request.get_full_path())

    return wrapper
