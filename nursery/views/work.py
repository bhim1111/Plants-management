import csv
from datetime import timedelta

from django.contrib import messages
from django.db.models import Prefetch, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .. import reports
from ..forms import SpeciesForm, TaskForm
from ..models import ZERO, Batch, Location, OrderLine, Species, Task
from .common import first_error, manager_required


def today(request):
    active = Batch.objects.active().select_related("species").order_by("species__name", "pk")
    benches = list(Location.objects.prefetch_related(Prefetch("batches", queryset=active, to_attr="live")))
    for bench in benches:
        bench.count = sum(b.quantity for b in bench.live)
        bench.percent = round(bench.count / bench.capacity * 100) if bench.capacity else 0
    batches = [b for bench in benches for b in bench.live]
    date = timezone.localdate()
    return render(request, "nursery/today.html", {
        "date": date,
        "benches": benches,
        "plants": sum(b.quantity for b in batches),
        "thirsty": sorted((b for b in batches if b.needs_water), key=lambda b: -b.days_overdue),
        "sold_today": reports.live_orders(date).aggregate(n=Sum("total"))["n"] or ZERO,
        "low": reports.low_stock(),
        "low_supplies": reports.low_supplies(),
        "tasks": Task.objects.filter(done_at=None, due_on__lte=date + timedelta(days=7))
                             .select_related("batch__species", "assignee"),
        "task_form": TaskForm(),
    })


@require_POST
def task_add(request):
    form = TaskForm(request.POST)
    if form.is_valid():
        form.save()
        messages.success(request, "Task added.")
    else:
        messages.error(request, first_error(form))
    return redirect("today")


@require_POST
def task_done(request, pk):
    Task.objects.filter(pk=pk, done_at=None).update(done_at=timezone.now())
    return redirect("today")


@manager_required
def reports_page(request):
    days = request.GET.get("days", "30")
    days = int(days) if days in ("30", "90", "365") else 30
    return render(request, "nursery/reports.html", {
        "days": days, "periods": [30, 90, 365],
        # Bars per day stop being readable past about three months.
        "sales": reports.daily_sales(min(days, 90)),
        "losses": reports.losses(days),
        "sellers": reports.best_sellers(days)[:15],
    })


def _cell(value):
    """Stop spreadsheet apps running text such as '=cmd()' as a formula."""
    text = str(value)
    return "'" + text if text[:1] in "=+-@\t\r" and text else text


@manager_required
def sales_csv(request):
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="sales-{timezone.localdate()}.csv"'
    writer = csv.writer(response)
    writer.writerow(["Sale", "Date", "Customer", "Batch", "Plant", "Quantity", "Unit price", "Line total", "Paid"])
    lines = (OrderLine.objects.filter(order__voided_at=None)
             .select_related("order__customer", "batch__species").order_by("order__created_at", "pk"))
    for line in lines:
        order = line.order
        writer.writerow([
            order.number, timezone.localdate(order.created_at), _cell(order.customer or "Walk-in"), line.batch.code,
            _cell(line.batch.species.name), line.quantity, line.unit_price, line.total, "yes" if order.paid_at else "no"])
    return response


def species_list(request):
    return render(request, "nursery/species.html", {"species": reports.with_stock().order_by("name")})


@manager_required
def species_edit(request, pk=None):
    item = get_object_or_404(Species, pk=pk) if pk else None
    form = SpeciesForm(request.POST or None, instance=item)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        messages.success(request, f"Saved {saved.name}.")
        return redirect("species")
    return render(request, "nursery/form.html", {
        "form": form, "title": f"Edit {item.name}" if item else "Add a species", "submit": "Save species",
        "back": reverse("species")})
