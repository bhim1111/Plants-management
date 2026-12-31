from django.contrib.auth.decorators import user_passes_test
from django.core.exceptions import PermissionDenied


def _is_manager(user):
    if user.is_staff:
        return True
    raise PermissionDenied


# Managers (Django's "staff status") set prices, fix counts, void sales and see costs.
manager_required = user_passes_test(_is_manager)


def first_error(form):
    """One readable sentence for a form shown in a flash message."""
    name, errors = next(iter(form.errors.items()))
    label = form.fields[name].label or name.replace("_", " ").capitalize() if name in form.fields else ""
    return f"{label}: {errors[0]}" if label else errors[0]
