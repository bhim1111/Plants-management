from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from nursery import payroll, services
from nursery.models import Advance, Attendance, Payslip, StaffMember, Supply

NOV = date(2026, 11, 1)  # 30 days


class Base(TestCase):
    def setUp(self):
        User = get_user_model()
        self.staff = User.objects.create_user("staff", password="x")
        self.manager = User.objects.create_user("manager", password="x", is_staff=True)
        self.client.force_login(self.manager)
        clock = patch("django.utils.timezone.localdate", return_value=date(2026, 12, 15))
        clock.start()
        self.addCleanup(clock.stop)


class SupplyTests(Base):
    def setUp(self):
        super().setUp()
        self.supply = services.add_supply(Supply(name="Compost", unit="kg", low_level=5, unit_cost=10), Decimal("0.3"), self.manager)

    def act(self, action, **data):
        return self.client.post(reverse("inventory_act", args=[self.supply.pk, action]),
                                {f"{action}-{k}": v for k, v in data.items()})

    def assertStock(self, expected):
        self.supply.refresh_from_db()
        self.assertEqual(self.supply.quantity, Decimal(expected))
        self.assertEqual(sum(m.delta for m in self.supply.moves.all()), Decimal(expected))

    def test_use_receive_and_count_keep_history_in_step(self):
        self.act("use", quantity="0.1")
        self.act("use", quantity="0.2")
        self.assertStock("0")
        self.act("receive", quantity="20", unit_cost="12")
        self.assertEqual(Supply.objects.get().unit_cost, 12)
        self.act("receive", quantity="1", unit_cost="")
        self.assertEqual(Supply.objects.get().unit_cost, 12)
        self.act("count", quantity="19.5")
        self.assertStock("19.5")

    def test_bad_amounts_change_nothing(self):
        for value in ("0.4", "0", "-1", "x", "NaN"):
            self.act("use", quantity=value)
            self.assertStock("0.3")

    def test_staff_can_use_and_receive_but_not_see_or_change_costs(self):
        self.client.force_login(self.staff)
        self.act("receive", quantity="5", unit_cost="99")
        self.act("count", quantity="1")
        self.assertStock("5.3")
        self.assertEqual(self.supply.unit_cost, 10)
        for url in (reverse("inventory"), self.supply.get_absolute_url()):
            response = self.client.get(url)
            self.assertContains(response, "5.3 kg")
            self.assertNotContains(response, "Value")
        for url in (reverse("inventory_add"), reverse("inventory_edit", args=[self.supply.pk])):
            self.assertEqual(self.client.get(url).status_code, 403)

    def test_add_and_edit_forms(self):
        data = {"name": "Pots", "category": "pots", "unit": "pieces", "low_level": 10, "unit_cost": 2, "supplier": ""}
        self.client.post(reverse("inventory_add"), {**data, "opening": 7})
        pots = Supply.objects.get(name="Pots")
        self.client.post(reverse("inventory_edit", args=[pots.pk]), {**data, "name": "Big pots", "opening": 500})
        pots.refresh_from_db()
        self.assertEqual((pots.name, pots.quantity), ("Big pots", 7))
        self.assertContains(self.client.get(reverse("today")), "Big pots")


class PayTests(Base):
    def person(self, **kwargs):
        return StaffMember.objects.create(**{"name": "Gardener", "rate": 30000, "started_on": NOV, **kwargs})

    def mark(self, person, **days):
        for status, numbers in days.items():
            for n in numbers:
                payroll.mark_attendance(NOV.replace(day=n), {person.pk: status}, self.manager)

    def pay(self, person, **data):
        return self.client.post(reverse("payroll_pay", args=[person.pk, "2026-11"]), {"method": "cash", **data})

    def test_monthly_salary_loses_absences_only(self):
        person = self.person()
        self.mark(person, present=[2], half=[3], leave=[4], absent=[5])
        self.assertEqual(payroll.draft_for(person, NOV).earned, 28500)

    def test_monthly_salary_is_shared_out_for_joining_and_leaving(self):
        person = self.person(started_on=date(2026, 11, 11), ended_on=date(2026, 11, 20))
        self.assertEqual(payroll.draft_for(person, NOV).earned, 10000)
        self.assertEqual(payroll.month_rows(date(2026, 12, 1)), [])

    def test_daily_wage_pays_marked_days_only(self):
        person = self.person(pay_type="daily", rate=900)
        self.mark(person, present=[2, 3], half=[4], leave=[5], absent=[6])
        slip = payroll.draft_for(person, NOV)
        self.assertEqual((slip.earned, slip.unmarked), (3150, 25))

    def test_pay_once_with_advance_then_cancel(self):
        person = self.person()
        self.client.post(reverse("staff_advance", args=[person.pk]), {"amount": 5000, "given_on": "2026-11-20"})
        advance = Advance.objects.get()
        self.pay(person, seen="30000.00", bonus="1000", deduction="500", advance_taken="4000")
        self.pay(person, seen="30000.00")
        slip = Payslip.objects.get()
        self.assertEqual((slip.net, slip.user), (26500, self.manager))
        self.assertEqual(payroll.advances_owed()[person.pk], 1000)
        self.client.post(reverse("staff_advance_void", args=[advance.pk]))
        advance.refresh_from_db()
        self.assertIsNone(advance.voided_at)
        self.client.post(reverse("payroll_void", args=[slip.pk]))
        self.assertEqual(payroll.advances_owed()[person.pk], 5000)
        self.client.post(reverse("staff_advance_void", args=[advance.pk]))
        self.assertEqual(payroll.advances_owed()[person.pk], 0)
        self.pay(person, seen="30000.00")
        self.assertEqual(payroll.paid_slips().get().net, 30000)

    def test_refused_payments_save_nothing(self):
        person = self.person()
        for bad in ({"seen": "29999"}, {"seen": ""}, {"seen": "30000", "deduction": "30001"},
                    {"seen": "30000", "advance_taken": "1"}, {"seen": "30000", "bonus": "-5"}):
            with self.subTest(bad):
                self.assertEqual(self.pay(person, **bad).status_code, 200)
                self.assertFalse(Payslip.objects.exists())
        future = self.client.get(reverse("payroll_pay", args=[person.pk, "2027-01"]))
        self.assertEqual(future.status_code, 404)

    def test_pay_page_sends_the_amount_it_shows(self):
        person = self.person()
        for response in (self.client.get(reverse("payroll_pay", args=[person.pk, "2026-11"])), self.pay(person, seen="5")):
            self.assertContains(response, 'name="seen"', count=1)
            self.assertContains(response, 'name="seen" value="30000.00"')

    def test_attendance_page_saves_clears_and_locks(self):
        person = self.person()

        def post(day, status):
            self.client.post(reverse("attendance"), {"date": day, f"mark_{person.pk}": status})
            return list(Attendance.objects.values_list("status", flat=True))

        self.assertEqual(post("2026-11-02", "absent"), ["absent"])
        self.assertEqual(post("2026-11-02", "half"), ["half"])
        self.assertEqual(post("2026-11-02", ""), [])
        self.assertEqual(post("2026-12-16", "present"), [])
        self.assertEqual(post("2026-10-31", "present"), [])
        self.assertEqual(post("nonsense", "present"), [])
        self.pay(person, seen="30000")
        self.assertEqual(post("2026-11-02", "absent"), [])
        self.assertContains(self.client.get(reverse("attendance") + "?date=2026-11-02"), "Month already paid")

    def test_staff_form_checks_dates(self):
        data = {"name": "A", "pay_type": "daily", "rate": 5, "started_on": "2026-11-02"}
        self.assertContains(self.client.post(reverse("staff_add"), {**data, "ended_on": "2026-11-01"}), "before the first day")
        self.client.post(reverse("staff_add"), data)
        self.assertEqual(StaffMember.objects.get().name, "A")

    def test_only_managers_reach_staff_and_pay(self):
        person = self.person()
        self.pay(person, seen="30000")
        slip = Payslip.objects.get()
        advance = Advance.objects.create(staff=person, amount=5)
        gets = [reverse("staff"), reverse("staff_add"), person.get_absolute_url(), reverse("staff_edit", args=[person.pk]),
                reverse("attendance"), reverse("payroll"), reverse("payroll_pay", args=[person.pk, "2026-12"]),
                slip.get_absolute_url()]
        posts = [reverse("staff_advance", args=[person.pk]), reverse("staff_advance_void", args=[advance.pk]),
                 reverse("payroll_void", args=[slip.pk]), reverse("attendance"),
                 reverse("payroll_pay", args=[person.pk, "2026-12"])]
        for url in [*gets, reverse("payroll") + "?month=2026-11", reverse("payroll") + "?month=0001-01"]:
            self.assertEqual(self.client.get(url).status_code, 200, url)
        self.client.force_login(self.staff)
        for method, urls in ((self.client.get, gets), (self.client.post, posts)):
            for url in urls:
                self.assertEqual(method(url).status_code, 403, url)
