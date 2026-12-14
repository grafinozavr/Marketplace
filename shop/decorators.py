from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied


def seller_required(view_func):
    """Разграничение доступа: функция доступна только продавцам."""
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return login_required(lambda req: None)(request)
        if not hasattr(request.user, 'seller'):
            raise PermissionDenied('Доступ только для продавцов.')
        return view_func(request, *args, **kwargs)
    return wrapper
