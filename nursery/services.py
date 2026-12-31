"""Every stock change goes through here, so counts and history always agree."""
import uuid

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from .models import ZERO, Batch, BatchEvent, Order, OrderLine, Stage, Supply, SupplyMove

Kind = BatchEvent.Kind


class NurseryError(Exception):
    """A rule was broken. The message is written for the person at the bench."""


def _record(batch, kind, user, delta=0, *, reason="", note="", order=None, when=None):
    """Apply `delta` and write the matching event. Call inside a transaction."""
    if delta:
        # Conditional update: the stock check and the change are one statement.
        rows = Batch.objects.filter(pk=batch.pk, quantity__gte=max(0, -delta))
        if not rows.update(quantity=F("quantity") + delta):
            batch.refresh_from_db(fields=["quantity"])
            raise NurseryError(f"{batch.code} has only {batch.quantity} left.")
        batch.refresh_from_db(fields=["quantity"])
    return BatchEvent.objects.create(
        batch=batch, kind=kind, delta=delta, stage=batch.stage, reason=reason,
        note=note, order=order, user=user, at=when or timezone.now())


def _positive(quantity):
    if quantity < 1:
        raise NurseryError("Enter a quantity of at least 1.")


def _new_code(batch):
    letters = "".join(c for c in batch.species.name.upper() if c.isascii() and c.isalpha())[:3] or "PLT"
    year, week, _ = batch.started_on.isocalendar()
    return f"{letters}-{year % 100:02d}{week:02d}-{batch.pk}"


def _save_new(batch):
    batch.code = f"new-{uuid.uuid4().hex[:20]}"
    batch.save()
    batch.code = _new_code(batch)
    batch.save(update_fields=["code"])


@transaction.atomic
def start_batch(batch, quantity, user, *, when=None):
    """Save an unsaved Batch and give it its opening count."""
    _positive(quantity)
    _save_new(batch)
    _record(batch, Kind.START, user, quantity, note=batch.source, when=when)
    return batch


@transaction.atomic
def record_loss(batch, quantity, reason, user, *, note="", when=None):
    _positive(quantity)
    return _record(batch, Kind.LOSS, user, -quantity, reason=reason, note=note, when=when)


@transaction.atomic
def count_stock(batch, counted, user, *, note=""):
    """Set the quantity to what was physically counted."""
    current = Batch.objects.select_for_update().get(pk=batch.pk).quantity
    return _record(batch, Kind.COUNT, user, counted - current, note=note or f"Counted {counted}")


@transaction.atomic
def split_batch(batch, quantity, location, user):
    """Move part of a batch elsewhere under its own code, keeping the link back."""
    _positive(quantity)
    batch.refresh_from_db()
    if quantity >= batch.quantity:
        raise NurseryError(f"Split off fewer than {batch.quantity}, or move the whole batch instead.")
    child = Batch(
        species=batch.species, location=location, parent=batch, stage=batch.stage, unit_cost=batch.unit_cost,
        source=batch.source, started_on=batch.started_on, last_watered_on=batch.last_watered_on)
    _save_new(child)
    _record(batch, Kind.SPLIT_OUT, user, -quantity, note=f"To {child.code}")
    _record(child, Kind.SPLIT_IN, user, quantity, note=f"From {batch.code}")
    return child


@transaction.atomic
def change_stage(batch, stage, user, *, when=None):
    if stage == batch.stage:
        return
    batch.stage = stage
    batch.save(update_fields=["stage"])
    _record(batch, Kind.STAGE, user, note=f"Now {Stage(stage).label.lower()}", when=when)


@transaction.atomic
def move_batch(batch, location, user, *, when=None):
    if location == batch.location:
        return
    batch.location = location
    batch.save(update_fields=["location"])
    _record(batch, Kind.MOVE, user, note=f"To {location}", when=when)


@transaction.atomic
def water(batch, user):
    batch.last_watered_on = timezone.localdate()
    batch.save(update_fields=["last_watered_on"])
    _record(batch, Kind.WATER, user)


@transaction.atomic
def sell(quantities, user, *, token=None, customer=None, payment=Order.Payment.CASH, discount=ZERO, when=None):
    """Sell `{batch_id: quantity}`. Prices come from the species, never the browser."""
    token = token or uuid.uuid4()
    existing = Order.objects.filter(token=token).first()
    if existing:
        return existing
    if not quantities:
        raise NurseryError("Add at least one plant to the sale.")
    if payment == Order.Payment.CREDIT and customer is None:
        raise NurseryError("Choose a customer to sell on account.")

    when = when or timezone.now()
    batches = Batch.objects.select_related("species").in_bulk(quantities)
    order = Order.objects.create(
        token=token, customer=customer, payment=payment, discount=discount, created_at=when, user=user,
        paid_at=None if payment == Order.Payment.CREDIT else when)
    subtotal = ZERO
    for batch_id, quantity in quantities.items():
        _positive(quantity)
        batch = batches.get(batch_id)
        if batch is None or batch.stage != Stage.READY:
            raise NurseryError("One of those batches is no longer ready to sell. Check the list and try again.")
        _record(batch, Kind.SALE, user, -quantity, order=order, note=order.number, when=when)
        line = OrderLine.objects.create(
            order=order, batch=batch, quantity=quantity,
            unit_price=batch.species.price, unit_cost=batch.unit_cost)
        subtotal += line.total
    if not ZERO <= discount <= subtotal:
        raise NurseryError("The discount can't be more than the sale.")
    order.total = subtotal - discount
    order.save(update_fields=["total"])
    return order


@transaction.atomic
def void_order(order, user):
    """Cancel a sale and put its plants back."""
    if not Order.objects.filter(pk=order.pk, voided_at=None).update(voided_at=timezone.now()):
        raise NurseryError(f"{order.number} is already void.")
    for line in order.lines.select_related("batch"):
        _record(line.batch, Kind.RETURN, user, line.quantity, order=order, note=order.number)
    order.refresh_from_db()


def _move_supply(supply, kind, user, *, delta=None, counted=None, note=""):
    """Change a supply by `delta`, or to `counted`, and write the matching move."""
    # Read, then write, under the lock. SQLite would do F() sums on decimals in
    # floating point, and 0.3 - 0.1 would no longer cover a request for 0.2.
    current = Supply.objects.select_for_update().get(pk=supply.pk).quantity
    if delta is None:
        delta = counted - current
    if current + delta < 0:
        raise NurseryError(f"There are only {current.normalize():f} {supply.unit} of {supply.name} left.")
    supply.quantity = current + delta
    supply.save(update_fields=["quantity"])
    return SupplyMove.objects.create(supply=supply, kind=kind, delta=delta, note=note, user=user)


def _more_than_zero(quantity):
    if quantity <= 0:
        raise NurseryError("Enter a quantity above 0.")


@transaction.atomic
def add_supply(supply, quantity, user):
    """Save an unsaved Supply and give it its opening count."""
    supply.save()
    _move_supply(supply, SupplyMove.Kind.COUNT, user, counted=quantity, note="Opening count")
    return supply


@transaction.atomic
def use_supply(supply, quantity, user, *, note=""):
    _more_than_zero(quantity)
    return _move_supply(supply, SupplyMove.Kind.USE, user, delta=-quantity, note=note)


@transaction.atomic
def receive_supply(supply, quantity, user, *, note="", unit_cost=None):
    _more_than_zero(quantity)
    if unit_cost is not None:
        supply.unit_cost = unit_cost
        supply.save(update_fields=["unit_cost"])
    return _move_supply(supply, SupplyMove.Kind.RECEIVE, user, delta=quantity, note=note)


@transaction.atomic
def count_supply(supply, counted, user, *, note=""):
    return _move_supply(supply, SupplyMove.Kind.COUNT, user, counted=counted, note=note)
