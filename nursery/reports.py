"""Read-only figures for the Today and Reports pages."""
from datetime import timedelta

from django.db.models import Count, ExpressionWrapper, DecimalField, F, Q, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone

from .models import ZERO, BatchEvent, Order, OrderLine, Species, Stage, Supply

MONEY = DecimalField(max_digits=14, decimal_places=2)


def live_orders(since):
    return Order.objects.filter(voided_at=None, created_at__date__gte=since)


def daily_sales(days):
    """One row per day, including days with no sales. Height is 0-100."""
    today = timezone.localdate()
    since = today - timedelta(days=days - 1)
    totals = dict(live_orders(since).annotate(day=TruncDate("created_at")).values_list("day").annotate(Sum("total")))
    rows = [{"day": d, "total": totals.get(d, ZERO)} for d in (since + timedelta(days=n) for n in range(days))]
    peak = max(r["total"] for r in rows) or 1
    for i, row in enumerate(rows):
        row["x"] = i * 10
        row["height"] = round(float(row["total"] / peak) * 100, 1)
        row["y"] = 100 - row["height"]
    return {"rows": rows, "peak": peak, "width": days * 10, "total": sum(r["total"] for r in rows)}


def _bars(rows):
    peak = max((r["value"] for r in rows), default=0) or 1
    for row in rows:
        row["width"] = round(row["value"] / peak * 100, 1)
    return rows


def losses(days):
    """Losses among plants *started* in the period, as a share of those plants.

    Using one cohort for both numbers keeps the rate honest: old batches dying
    this month don't get divided by new batches started this month.
    """
    since = timezone.localdate() - timedelta(days=days)
    events = BatchEvent.objects.filter(batch__started_on__gte=since)
    started = events.filter(kind="start").aggregate(n=Sum("delta"))["n"] or 0
    lost = events.filter(kind="loss")
    by_stage = dict(lost.order_by().values_list("stage").annotate(n=-Sum("delta")))
    by_reason = lost.order_by().values_list("reason").annotate(n=-Sum("delta")).order_by("-n")

    def percent(n):
        return round(n / started * 100, 1) if started else 0

    return {
        "started": started,
        "lost": sum(by_stage.values()),
        "percent": percent(sum(by_stage.values())),
        "stages": _bars([{"label": s.label, "value": by_stage.get(s.value, 0), "percent": percent(by_stage.get(s.value, 0))}
                         for s in Stage]),
        "reasons": _bars([{"label": BatchEvent.Reason(r).label if r else "Not given", "value": n, "percent": percent(n)}
                          for r, n in by_reason]),
    }


def best_sellers(days):
    """Margin is before order-level discounts, which belong to no single line."""
    since = timezone.localdate() - timedelta(days=days)
    revenue = ExpressionWrapper(F("quantity") * F("unit_price"), output_field=MONEY)
    cost = ExpressionWrapper(F("quantity") * F("unit_cost"), output_field=MONEY)
    return (OrderLine.objects.filter(order__voided_at=None, order__created_at__date__gte=since)
            .values(name=F("batch__species__name"))
            .annotate(units=Sum("quantity"), revenue=Sum(revenue), margin=Sum(revenue - cost, output_field=MONEY))
            .order_by("-revenue"))


def with_stock(species=None):
    """Species with how many are ready to sell and how many are still coming."""
    qs = Species.objects.all() if species is None else species
    return qs.annotate(
        ready=Sum("batches__quantity", filter=Q(batches__stage=Stage.READY), default=0),
        coming=Sum("batches__quantity", filter=~Q(batches__stage=Stage.READY), default=0),
        batch_count=Count("batches", filter=Q(batches__quantity__gt=0)))


def low_stock():
    return with_stock().filter(ready__lt=F("reorder_level")).order_by("ready")


def low_supplies():
    return Supply.objects.filter(quantity__lt=F("low_level"))
