"""Admin is for setup and staff accounts. Stock history is read-only here on
purpose: editing it would let counts and history drift apart."""
from django.contrib import admin

from .models import Batch, BatchEvent, Customer, Location, Order, Species, Task


class ReadOnly(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Species)
class SpeciesAdmin(admin.ModelAdmin):
    list_display = ["name", "botanical_name", "form", "price", "is_listed"]
    search_fields = ["name", "botanical_name"]


@admin.register(Batch)
class BatchAdmin(ReadOnly):
    list_display = ["code", "species", "stage", "location", "quantity"]
    list_filter = ["stage", "location"]
    search_fields = ["code", "species__name"]


@admin.register(BatchEvent)
class BatchEventAdmin(ReadOnly):
    list_display = ["at", "batch", "kind", "delta", "reason", "user"]
    list_filter = ["kind", "reason"]


@admin.register(Order)
class OrderAdmin(ReadOnly):
    list_display = ["number", "customer", "total", "payment", "created_at", "voided_at"]


admin.site.register([Location, Customer, Task])
