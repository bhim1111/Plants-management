"""Attendance, advances and pay.

Monthly salary: paid for every calendar day employed, less absences. Unmarked
days are paid, so weekly days off need no marking.
Daily wage: paid only for days marked present or paid leave. A half day is half.

Tax, social security and overtime are not worked out here. Use the bonus and
deduction boxes for them.
"""
from calendar import monthrange
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from .models import ZERO, Advance, Attendance, Payslip, PayType, StaffMember
from .services import NurseryError

CENT = Decimal("0.01")
HALF = Decimal("0.5")
Status = Attendance.Status


def month_end(month):
    return month.replace(day=monthrange(month.year, month.month)[1])


def next_month(month):
    return month_end(month) + timedelta(days=1)


def previous_month(month):
    return (month - timedelta(days=1)).replace(day=1)


def employed_between(first, last):
    return StaffMember.objects.filter(started_on__lte=last).filter(Q(ended_on=None) | Q(ended_on__gte=first))


def paid_slips(**filters):
    return Payslip.objects.filter(voided_at=None, **filters)


def advances_owed():
    """{staff_id: advances not yet taken back out of pay}"""
    owed = defaultdict(lambda: ZERO)
    for pk, total in Advance.objects.filter(voided_at=None).order_by().values_list("staff").annotate(Sum("amount")):
        owed[pk] += total
    for pk, total in paid_slips().order_by().values_list("staff").annotate(Sum("advance_taken")):
        owed[pk] -= total
    return defaultdict(lambda: ZERO, {pk: total.quantize(CENT) for pk, total in owed.items()})


def _draft(staff, month, marks, owed):
    """An unsaved Payslip. `marks` is {date: status} for the month."""
    first, last = max(month, staff.started_on), min(month_end(month), staff.ended_on or date.max)
    employed = max(0, (last - first).days + 1)
    marks = {day: status for day, status in marks.items() if first <= day <= last}
    n = Counter(marks.values())
    if staff.pay_type == PayType.MONTHLY:
        days = employed - n[Status.ABSENT] - n[Status.HALF] * HALF
        earned = staff.rate * days / month_end(month).day
    else:
        days = n[Status.PRESENT] + n[Status.LEAVE] + n[Status.HALF] * HALF
        earned = staff.rate * days
    earned = Decimal(earned).quantize(CENT, ROUND_HALF_UP)
    taken = min(owed, earned)
    slip = Payslip(
        staff=staff, month=month, pay_type=staff.pay_type, rate=staff.rate, present=n[Status.PRESENT],
        half=n[Status.HALF], leave=n[Status.LEAVE], absent=n[Status.ABSENT], days_paid=days,
        earned=earned, advance_taken=taken, net=earned - taken)
    slip.owed = owed
    so_far = (min(last, timezone.localdate()) - first).days + 1
    slip.unmarked = max(0, so_far - sum(1 for day in marks if day <= timezone.localdate()))
    return slip


def month_rows(month):
    """A payslip for everyone employed in the month: the paid one, or a draft (no pk)."""
    last = month_end(month)
    marks = defaultdict(dict)
    for mark in Attendance.objects.filter(date__range=(month, last)):
        marks[mark.staff_id][mark.date] = mark.status
    paid = {slip.staff_id: slip for slip in paid_slips(month=month).select_related("staff")}
    owed = advances_owed()
    people = StaffMember.objects.filter(
        Q(pk__in=paid) | Q(pk__in=employed_between(month, last).values("pk")))
    return [paid.get(p.pk) or _draft(p, month, marks[p.pk], owed[p.pk]) for p in people]


def draft_for(staff, month):
    marks = dict(staff.attendance.filter(date__range=(month, month_end(month))).values_list("date", "status"))
    return _draft(staff, month, marks, advances_owed()[staff.pk])


@transaction.atomic
def pay(staff, month, user, *, seen, bonus=ZERO, deduction=ZERO, advance_taken=ZERO, method=Payslip.Method.CASH, note=""):
    """Record a month's pay. `seen` is the earned figure the manager was looking at."""
    if month > timezone.localdate():
        raise NurseryError("That month hasn't started yet.")
    if paid_slips(staff=staff, month=month).exists():
        raise NurseryError(f"{staff.name} has already been paid for {month:%B %Y}.")
    slip = draft_for(staff, month)
    if slip.earned != seen:
        raise NurseryError("Attendance or pay changed while this page was open. Check the new amount, then pay.")
    if advance_taken > slip.owed:
        raise NurseryError(f"{staff.name} only owes {slip.owed} in advances.")
    if slip.earned + bonus <= 0:
        raise NurseryError(f"There is nothing to pay {staff.name} for {month:%B %Y}. Mark attendance first.")
    slip.net = slip.earned + bonus - deduction - advance_taken
    if slip.net < 0:
        raise NurseryError("The deductions are more than the pay. Lower the deduction or the advance taken back.")
    slip.bonus, slip.deduction, slip.advance_taken = bonus, deduction, advance_taken
    slip.method, slip.note, slip.user = method, note, user
    slip.save()
    return slip


@transaction.atomic
def void_slip(slip):
    """Undo a payment. Any advance it took back is owed again."""
    if not paid_slips(pk=slip.pk).update(voided_at=timezone.now()):
        raise NurseryError(f"{slip.number} is already cancelled.")


@transaction.atomic
def void_advance(advance):
    if advance.voided_at:
        raise NurseryError("That advance is already cancelled.")
    if advances_owed()[advance.staff_id] < advance.amount:
        raise NurseryError("That advance has already been taken out of pay. Cancel the payslip first.")
    advance.voided_at = timezone.now()
    advance.save(update_fields=["voided_at"])


@transaction.atomic
def mark_attendance(day, marks, user):
    """Save `{staff_id: status}`; a blank status clears the mark. Paid months are locked."""
    if day > timezone.localdate():
        raise NurseryError("Attendance can't be marked for a future day.")
    locked = set(paid_slips(month=day.replace(day=1)).values_list("staff", flat=True))
    allowed = set(employed_between(day, day).values_list("pk", flat=True)) - locked
    for pk, status in marks.items():
        if pk not in allowed:
            continue
        if status in Status.values:
            Attendance.objects.update_or_create(staff_id=pk, date=day, defaults={"status": status, "user": user})
        elif status == "":
            Attendance.objects.filter(staff_id=pk, date=day).delete()
