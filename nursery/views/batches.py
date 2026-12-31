import io

import segno
from django.conf import settings
from django.contrib import messages
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.safestring import mark_safe
from django.views.decorators.http import require_POST

from .. import services
from ..forms import BatchForm, CountForm, LossForm, PlaceForm, SplitForm
from ..models import Batch, Location, Stage
from .common import first_error


def get_batch(code):
    return get_object_or_404(Batch.objects.select_related("species", "location", "parent"), code=code)


def index(request):
    batches = Batch.objects.select_related("species", "location")
    query = request.GET.get("q", "").strip()
    stage = request.GET.get("stage", "")
    place = request.GET.get("location", "")
    if query:
        batches = batches.filter(Q(code__icontains=query) | Q(species__name__icontains=query)
                                 | Q(species__botanical_name__icontains=query))
    if stage in Stage.values:
        batches = batches.filter(stage=stage)
    if place.isdigit():
        batches = batches.filter(location_id=place)
    if not request.GET.get("empty"):
        batches = batches.active()
    return render(request, "nursery/batches.html", {
        "batches": batches[:300], "query": query, "stage": stage, "place": place,
        "stages": Stage.choices, "locations": Location.objects.all()})


def add(request):
    form = BatchForm(request.POST or None, initial={"species": request.GET.get("species")})
    if request.method == "POST" and form.is_valid():
        batch = form.save(commit=False)
        # A batch counts as watered on the day it is potted.
        batch.last_watered_on = batch.started_on
        services.start_batch(batch, form.cleaned_data["quantity"], request.user)
        messages.success(request, f"Started {batch.code}. Print its label next.")
        return redirect(batch)
    return render(request, "nursery/form.html", {
        "form": form, "title": "Start a batch", "submit": "Start batch", "back": reverse("batches"),
        "needs_setup": not Location.objects.exists()})


def detail(request, code):
    batch = get_batch(code)
    return render(request, "nursery/batch.html", {
        "batch": batch,
        "events": batch.events.select_related("user", "order")[:200],
        "children": batch.children.all(),
        "loss_form": LossForm(prefix="loss"),
        "split_form": SplitForm(prefix="split"),
        "place_form": PlaceForm(prefix="place", initial={"stage": batch.stage, "location": batch.location_id}),
        "count_form": CountForm(prefix="count", initial={"quantity": batch.quantity}),
    })


@require_POST
def act(request, code, action):
    """Handles the small forms on the batch page."""
    batch = get_batch(code)
    form_class = {"loss": LossForm, "split": SplitForm, "place": PlaceForm, "count": CountForm}.get(action)
    if form_class is None:
        raise Http404
    if action == "count" and not request.user.is_staff:
        messages.error(request, "Only a manager can correct a count.")
        return redirect(batch)
    form = form_class(request.POST, prefix=action)
    if not form.is_valid():
        messages.error(request, first_error(form))
        return redirect(batch)
    data = form.cleaned_data
    try:
        if action == "loss":
            services.record_loss(batch, data["quantity"], data["reason"], request.user, note=data["note"])
            messages.success(request, f"Recorded a loss of {data['quantity']}. {batch.quantity} left.")
        elif action == "split":
            child = services.split_batch(batch, data["quantity"], data["location"], request.user)
            messages.success(request, f"Split {data['quantity']} into {child.code}.")
            return redirect(child)
        elif action == "place":
            services.change_stage(batch, data["stage"], request.user)
            services.move_batch(batch, data["location"], request.user)
            messages.success(request, f"{batch.code} is {batch.get_stage_display().lower()}, in {batch.location}.")
        else:
            services.count_stock(batch, data["quantity"], request.user, note=data["note"])
            messages.success(request, f"Count set to {batch.quantity}.")
    except services.NurseryError as error:
        messages.error(request, str(error))
    return redirect(batch)


@require_POST
def water(request, code):
    batch = get_batch(code)
    services.water(batch, request.user)
    if request.headers.get("X-Requested-With") == "fetch":
        return HttpResponse(status=204)
    messages.success(request, f"Watered {batch.code}.")
    return redirect(batch)


def label(request, code):
    batch = get_batch(code)
    path = reverse("scan", args=[batch.code])
    url = settings.SITE_URL + path if settings.SITE_URL else request.build_absolute_uri(path)
    out = io.BytesIO()
    segno.make(url, error="m").save(out, kind="svg", xmldecl=False, svgns=True, scale=1, border=2, omitsize=True)
    try:
        copies = min(max(int(request.GET.get("copies", 6)), 1), 120)
    except ValueError:
        copies = 6
    return render(request, "nursery/label.html", {
        "batch": batch, "copies": copies, "range": range(copies), "url": url,
        # Safe: segno output built from our own URL, contains only path data.
        "qr": mark_safe(out.getvalue().decode())})
