"""Staff, attendance and pay. Managers only."""
from datetime import datetime

from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .. import payroll
from ..forms import AdvanceForm, PayForm, StaffForm
from ..models import ZERO, Advance, Attendance, Payslip, StaffMember
from ..services import NurseryError
from .common import first_error, manager_required


def _read_date(text, pattern):
    """A date from the address bar, or None if it is missing or silly."""
    try:
        found = datetime.strptime(text or "", pattern).date()
    except ValueError:
        return None
    return found if 2000 <= found.year <= 2100 else None


def _this_month():
    return timezone.localdate().replace(day=1)


@manager_required
def index(request):
    people = list(StaffMember.objects.all())
    owed = payroll.advances_owed()
    marks = dict(Attendance.objects.filter(date=timezone.localdate()).values_list("staff", "status"))
    for person in people:
        person.owed = owed[person.pk]
        person.today = Attendance.Status(marks[person.pk]).label if person.pk in marks else ""
    return render(request, "nursery/staff.html", {
        "people": [p for p in people if not p.has_left], "left": [p for p in people if p.has_left]})


@manager_required
def edit(request, pk=None):
    person = get_object_or_404(StaffMember, pk=pk) if pk else None
    title = f"Edit {person.name}" if person else "Add a staff member"
    form = StaffForm(request.POST or None, instance=person)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        messages.success(request, f"Saved {saved.name}.")
        return redirect(saved)
    return render(request, "nursery/form.html", {
        "form": form, "title": title, "submit": "Save",
        "back": person.get_absolute_url() if person else reverse("staff")})


@manager_required
def detail(request, pk):
    person = get_object_or_404(StaffMember.objects.select_related("user"), pk=pk)
    return render(request, "nursery/staff_person.html", {
        "person": person, "owed": payroll.advances_owed()[person.pk],
        "advances": person.advances.all()[:50], "slips": person.payslips.all()[:60],
        "marks": person.attendance.all()[:31], "advance_form": AdvanceForm()})


@require_POST
@manager_required
def advance_add(request, pk):
    person = get_object_or_404(StaffMember, pk=pk)
    form = AdvanceForm(request.POST)
    if form.is_valid():
        advance = form.save(commit=False)
        advance.staff, advance.user = person, request.user
        advance.save()
        messages.success(request, f"Advance recorded for {person.name}.")
    else:
        messages.error(request, first_error(form))
    return redirect(person)


@require_POST
@manager_required
def advance_void(request, pk):
    advance = get_object_or_404(Advance.objects.select_related("staff"), pk=pk)
    try:
        payroll.void_advance(advance)
        messages.success(request, "Advance cancelled.")
    except NurseryError as error:
        messages.error(request, str(error))
    return redirect(advance.staff)


@manager_required
def attendance(request):
    today = timezone.localdate()
    if request.method == "POST":
        day = _read_date(request.POST.get("date"), "%Y-%m-%d")
        if day is None:
            messages.error(request, "Choose a date first.")
            return redirect("attendance")
        marks = {int(key[5:]): value for key, value in request.POST.items()
                 if key.startswith("mark_") and key[5:].isdecimal()}
        try:
            payroll.mark_attendance(day, marks, request.user)
            messages.success(request, f"Attendance saved for {day:%A} {day.day} {day:%B}.")
        except NurseryError as error:
            messages.error(request, str(error))
        return redirect(reverse("attendance") + f"?date={day}")

    day = min(_read_date(request.GET.get("date"), "%Y-%m-%d") or today, today)
    marks = dict(Attendance.objects.filter(date=day).values_list("staff", "status"))
    locked = set(payroll.paid_slips(month=day.replace(day=1)).values_list("staff", flat=True))
    people = list(payroll.employed_between(day, day))
    for person in people:
        person.mark, person.locked = marks.get(person.pk, ""), person.pk in locked
    return render(request, "nursery/attendance.html", {
        "day": day, "today": today, "people": people, "statuses": Attendance.Status.choices,
        "can_save": any(not p.locked for p in people)})


@manager_required
def payroll_page(request):
    this_month = _this_month()
    month = min(_read_date(request.GET.get("month"), "%Y-%m") or this_month, this_month)
    rows = payroll.month_rows(month)
    return render(request, "nursery/payroll.html", {
        "month": month, "previous": payroll.previous_month(month),
        "next": payroll.next_month(month) if month < this_month else None,
        "rows": rows, "unfinished": month == this_month,
        "to_pay": sum((r.net for r in rows if not r.pk), ZERO), "paid": sum((r.net for r in rows if r.pk), ZERO)})


@manager_required
def pay(request, pk, month):
    person = get_object_or_404(StaffMember, pk=pk)
    month = _read_date(month, "%Y-%m")
    if month is None or month > _this_month():
        raise Http404
    done = payroll.paid_slips(staff=person, month=month).first()
    if done:
        return redirect(done)
    draft = payroll.draft_for(person, month)
    form = PayForm(request.POST or None, initial={"seen": draft.earned, "advance_taken": draft.advance_taken})
    if request.method == "POST" and form.is_valid():
        try:
            slip = payroll.pay(person, month, request.user, **form.cleaned_data)
            messages.success(request, f"Payment to {person.name} recorded.")
            return redirect(slip)
        except NurseryError as error:
            messages.error(request, str(error))
    if form.is_bound:
        # A refused payment goes back with the amount now on screen, ready to try again.
        form.data = form.data.copy()
        form.data["seen"] = draft.earned
    return render(request, "nursery/pay.html", {
        "form": form, "slip": draft, "person": person, "month": month,
        "unfinished": payroll.month_end(month) >= timezone.localdate()})


@manager_required
def slip(request, pk):
    item = get_object_or_404(Payslip.objects.select_related("staff", "user"), pk=pk)
    return render(request, "nursery/payslip.html", {"slip": item})


@require_POST
@manager_required
def slip_void(request, pk):
    item = get_object_or_404(Payslip, pk=pk)
    try:
        payroll.void_slip(item)
        messages.success(request, f"{item.number} is cancelled. The month can be paid again.")
    except NurseryError as error:
        messages.error(request, str(error))
    return redirect(item)
