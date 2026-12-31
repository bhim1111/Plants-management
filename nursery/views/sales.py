import uuid

from django.contrib import messages
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .. import services
from ..forms import CustomerForm, SaleForm
from ..models import ZERO, Batch, Customer, Order
from .common import first_error, manager_required


def _quantities(post):
    """Read the qty_<batch id> inputs, ignoring blanks and zeros."""
    found = {}
    for key, value in post.items():
        if key.startswith("qty_") and value.strip() not in ("", "0"):
            try:
                found[int(key[4:])] = int(value)
            except ValueError:
                raise services.NurseryError("Quantities must be whole numbers.") from None
    return found


def sell(request):
    form = SaleForm(request.POST or None, initial={"token": uuid.uuid4(), "customer": request.GET.get("customer")})
    kept = {}
    if request.method == "POST":
        try:
            kept = _quantities(request.POST)
            if form.is_valid():
                order = services.sell(kept, request.user, **form.cleaned_data)
                messages.success(request, f"Sold. {order.number} is saved.", extra_tags="sold")
                return redirect(order)
            messages.error(request, first_error(form))
        except services.NurseryError as error:
            messages.error(request, str(error))
    batches = list(Batch.objects.sellable().select_related("species", "location").order_by("species__name", "started_on"))
    for batch in batches:
        batch.chosen = kept.get(batch.pk, 0)
    return render(request, "nursery/sell.html", {"form": form, "batches": batches})


def orders(request):
    qs = Order.objects.select_related("customer").annotate(units=Sum("lines__quantity"))
    show = request.GET.get("show", "")
    if show == "owed":
        qs = qs.filter(paid_at=None, voided_at=None)
    owed = Order.objects.filter(paid_at=None, voided_at=None).aggregate(n=Sum("total"))["n"] or ZERO
    return render(request, "nursery/orders.html", {"orders": qs[:200], "show": show, "owed": owed})


def order(request, pk):
    item = get_object_or_404(Order.objects.select_related("customer", "user"), pk=pk)
    return render(request, "nursery/order.html", {
        "order": item, "lines": item.lines.select_related("batch__species")})


@require_POST
def mark_paid(request, pk):
    updated = Order.objects.filter(pk=pk, paid_at=None, voided_at=None).update(paid_at=timezone.now())
    if updated:
        messages.success(request, "Marked as paid.")
    return redirect("order", pk=pk)


@require_POST
@manager_required
def void(request, pk):
    item = get_object_or_404(Order, pk=pk)
    try:
        services.void_order(item, request.user)
        messages.success(request, f"{item.number} is void and its plants are back in stock.")
    except services.NurseryError as error:
        messages.error(request, str(error))
    return redirect(item)


def customers(request):
    form = CustomerForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        person = form.save()
        messages.success(request, f"Added {person.name}.")
        return redirect("customers")
    live = Q(orders__voided_at=None)
    people = Customer.objects.annotate(
        spent=Sum("orders__total", filter=live, default=ZERO),
        owed=Sum("orders__total", filter=live & Q(orders__paid_at=None), default=ZERO))
    return render(request, "nursery/customers.html", {"form": form, "people": people})
