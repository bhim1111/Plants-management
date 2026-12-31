"""Pots, soil, feed and other things the nursery uses. Costs are for managers only."""
from django.contrib import messages
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .. import reports, services
from ..forms import ReceiveForm, SupplyCountForm, SupplyForm, UseForm
from ..models import Supply
from .common import first_error, manager_required


def index(request):
    supplies = Supply.objects.all()
    query = request.GET.get("q", "").strip()
    category = request.GET.get("category", "")
    if query:
        supplies = supplies.filter(Q(name__icontains=query) | Q(supplier__icontains=query))
    if category in Supply.Category.values:
        supplies = supplies.filter(category=category)
    supplies = list(supplies)
    return render(request, "nursery/inventory.html", {
        "supplies": supplies, "query": query, "category": category, "categories": Supply.Category.choices,
        "low_count": reports.low_supplies().count(), "value": sum(s.value for s in supplies)})


@manager_required
def add(request):
    form = SupplyForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        supply = services.add_supply(form.save(commit=False), form.cleaned_data["opening"], request.user)
        messages.success(request, f"Added {supply.name}.")
        return redirect(supply)
    return render(request, "nursery/form.html", {
        "form": form, "title": "Add a supply", "submit": "Add supply", "back": reverse("inventory")})


@manager_required
def edit(request, pk):
    supply = get_object_or_404(Supply, pk=pk)
    form = SupplyForm(request.POST or None, instance=supply)
    if request.method == "POST" and form.is_valid():
        # Named fields only, so a count saved meanwhile is not overwritten.
        form.save(commit=False).save(update_fields=form.Meta.fields)
        messages.success(request, f"Saved {supply.name}.")
        return redirect(supply)
    return render(request, "nursery/form.html", {
        "form": form, "title": f"Edit {Supply.objects.get(pk=pk).name}", "submit": "Save supply",
        "back": supply.get_absolute_url()})


def detail(request, pk):
    supply = get_object_or_404(Supply, pk=pk)
    return render(request, "nursery/supply.html", {
        "supply": supply,
        "moves": supply.moves.select_related("user")[:200],
        "use_form": UseForm(prefix="use"),
        "receive_form": ReceiveForm(prefix="receive", manager=request.user.is_staff),
        "count_form": SupplyCountForm(prefix="count"),
    })


@require_POST
def act(request, pk, action):
    """Handles the small forms on the supply page."""
    supply = get_object_or_404(Supply, pk=pk)
    manager = request.user.is_staff
    if action == "use":
        form = UseForm(request.POST, prefix=action)
    elif action == "receive":
        form = ReceiveForm(request.POST, prefix=action, manager=manager)
    elif action == "count":
        if not manager:
            messages.error(request, "Only a manager can correct a count.")
            return redirect(supply)
        form = SupplyCountForm(request.POST, prefix=action)
    else:
        raise Http404
    if not form.is_valid():
        messages.error(request, first_error(form))
        return redirect(supply)
    data = form.cleaned_data
    try:
        if action == "use":
            services.use_supply(supply, data["quantity"], request.user, note=data["note"])
        elif action == "receive":
            services.receive_supply(supply, data["quantity"], request.user, note=data["note"],
                                    unit_cost=data.get("unit_cost"))
        else:
            services.count_supply(supply, data["quantity"], request.user, note=data["note"])
        messages.success(request, f"Saved. {supply.quantity.normalize():f} {supply.unit} of {supply.name} in stock.")
    except services.NurseryError as error:
        messages.error(request, str(error))
    return redirect(supply)
