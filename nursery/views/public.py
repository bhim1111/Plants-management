"""Pages customers see. No quantities, costs or customer data leave here."""
from django.contrib.auth.decorators import login_not_required
from django.shortcuts import get_object_or_404, redirect, render

from ..models import Batch, Species
from ..reports import with_stock


@login_not_required
def home(request):
    plants = with_stock(Species.objects.filter(is_listed=True)).filter(batch_count__gt=0).order_by("name")
    return render(request, "nursery/home.html", {"plants": plants})


@login_not_required
def plant(request, slug):
    item = get_object_or_404(with_stock(Species.objects.filter(is_listed=True)), slug=slug)
    return render(request, "nursery/plant.html", {"plant": item})


@login_not_required
def scan(request, code):
    """Target of the QR label: staff get the batch, customers get care advice."""
    batch = get_object_or_404(Batch.objects.select_related("species"), code=code)
    if request.user.is_authenticated:
        return redirect(batch)
    return redirect(batch.species)
