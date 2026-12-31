from django import template
from django.conf import settings
from django.contrib.humanize.templatetags.humanize import intcomma

register = template.Library()


@register.filter
def money(value):
    """1200 -> 'Rs 1,200', 1200.5 -> 'Rs 1,200.50'"""
    value = value or 0
    text = f"{value:.0f}" if value == int(value) else f"{value:.2f}"
    return f"{settings.NURSERY_CURRENCY} {intcomma(text)}"


@register.filter
def amount(value):
    """A supply count without spare zeros: 12.00 -> '12', 1200.50 -> '1,200.5'"""
    return intcomma(f"{(value or 0):.2f}".rstrip("0").rstrip("."))


@register.inclusion_tag("nursery/_flora.html")
def flora(species, seed=1, grow=1, droop=0, pot=True):
    """A canvas the plant engine draws on. Decorative: nearby text says the same."""
    return {"species": species, "seed": seed, "grow": grow, "droop": droop, "pot": pot}
