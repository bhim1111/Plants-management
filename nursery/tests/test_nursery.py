import uuid
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db.models import Sum
from django.test import TestCase
from django.urls import reverse

from nursery import reports, services
from nursery.models import Batch, Customer, Location, Order, Species, Stage


class Base(TestCase):
    def setUp(self):
        User = get_user_model()
        self.staff = User.objects.create_user("staff", password="x")
        self.manager = User.objects.create_user("manager", password="x", is_staff=True)
        self.species = Species.objects.create(name="Rose", form="flower", price=100, water_every_days=3)
        self.bench = Location.objects.create(name="Bench")
        self.shop = Location.objects.create(name="Shop")
        self.batch = self.make_batch()
        self.client.force_login(self.staff)

    def make_batch(self, quantity=50, stage=Stage.READY):
        return services.start_batch(
            Batch(species=self.species, location=self.bench, stage=stage, unit_cost=40), quantity, self.staff)

    def assertLedgerMatches(self):
        for batch in Batch.objects.all():
            self.assertEqual(batch.quantity, batch.events.aggregate(n=Sum("delta"))["n"], batch)


class StockTests(Base):
    def test_loss_cannot_exceed_stock(self):
        with self.assertRaises(services.NurseryError):
            services.record_loss(self.batch, 51, "pest", self.staff)
        self.assertEqual(self.batch.quantity, 50)
        self.assertLedgerMatches()

    def test_split_keeps_total_and_link(self):
        child = services.split_batch(self.batch, 20, self.shop, self.staff)
        self.batch.refresh_from_db()
        child.refresh_from_db()
        self.assertEqual((self.batch.quantity, child.quantity, child.parent), (30, 20, self.batch))
        self.assertNotEqual(child.code, self.batch.code)
        self.assertLedgerMatches()

    def test_cannot_split_off_everything(self):
        with self.assertRaises(services.NurseryError):
            services.split_batch(self.batch, 50, self.shop, self.staff)

    def test_count_sets_quantity(self):
        services.count_stock(self.batch, 47, self.manager)
        self.assertEqual(self.batch.quantity, 47)
        self.assertLedgerMatches()

    def test_split_plants_are_not_counted_as_started_twice(self):
        child = services.split_batch(self.batch, 20, self.shop, self.staff)
        services.record_loss(child, 5, "dry", self.staff)
        figures = reports.losses(30)
        self.assertEqual((figures["started"], figures["lost"], figures["percent"]), (50, 5, 10.0))


class SaleTests(Base):
    def post(self, **extra):
        data = {"token": uuid.uuid4(), "payment": "cash", f"qty_{self.batch.pk}": "3", **extra}
        return self.client.post(reverse("sell"), data)

    def test_sale_uses_server_price_and_takes_stock(self):
        self.post(discount="50", price="1", unit_price="1")
        order = Order.objects.get()
        self.batch.refresh_from_db()
        self.assertEqual((order.total, self.batch.quantity), (Decimal(250), 47))
        self.assertLedgerMatches()

    def test_double_submit_sells_once(self):
        token = uuid.uuid4()
        self.post(token=token)
        self.post(token=token)
        self.batch.refresh_from_db()
        self.assertEqual((Order.objects.count(), self.batch.quantity), (1, 47))

    def test_failed_sale_changes_nothing(self):
        other = self.make_batch(2)
        for bad in ({f"qty_{other.pk}": "5"}, {"discount": "9999"}, {"payment": "credit"},
                    {f"qty_{self.batch.pk}": "-2"}, {f"qty_{self.batch.pk}": "x"}, {f"qty_{self.batch.pk}": "9" * 30}):
            with self.subTest(bad):
                self.assertEqual(self.post(**bad).status_code, 200)
                self.batch.refresh_from_db()
                self.assertEqual((Order.objects.count(), self.batch.quantity), (0, 50))

    def test_cannot_sell_batch_that_is_not_ready(self):
        young = self.make_batch(stage=Stage.GROWING)
        with self.assertRaises(services.NurseryError):
            services.sell({young.pk: 1}, self.staff)

    def test_void_restores_stock_once_and_leaves_reports(self):
        order = services.sell({self.batch.pk: 4}, self.staff)
        services.void_order(order, self.manager)
        with self.assertRaises(services.NurseryError):
            services.void_order(order, self.manager)
        self.batch.refresh_from_db()
        self.assertEqual(self.batch.quantity, 50)
        self.assertEqual(reports.daily_sales(30)["total"], 0)
        self.assertLedgerMatches()

    def test_credit_sale_is_owed_until_paid(self):
        customer = Customer.objects.create(name="Shop")
        order = services.sell({self.batch.pk: 1}, self.staff, customer=customer, payment="credit")
        self.assertTrue(order.is_owed)
        self.client.post(reverse("order_paid", args=[order.pk]))
        order.refresh_from_db()
        self.assertFalse(order.is_owed)


class AccessTests(Base):
    def test_staff_cannot_use_manager_actions(self):
        order = services.sell({self.batch.pk: 1}, self.staff)
        self.assertEqual(self.client.post(reverse("order_void", args=[order.pk])).status_code, 403)
        for name in ("reports", "sales_csv", "species_add"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 403, name)
        self.client.post(reverse("batch_act", args=[self.batch.code, "count"]), {"count-quantity": 1})
        self.batch.refresh_from_db()
        self.assertEqual(self.batch.quantity, 49)

    def test_logged_out_visitors_only_see_public_pages(self):
        self.client.logout()
        for url in (reverse("home"), self.species.get_absolute_url(), reverse("login")):
            self.assertEqual(self.client.get(url).status_code, 200, url)
        for name in ("today", "sell", "batches", "orders", "customers", "reports", "species",
                     "inventory", "staff", "attendance", "payroll"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 302, name)

    def test_label_scan_goes_to_care_page_or_batch(self):
        scan = reverse("scan", args=[self.batch.code])
        self.assertRedirects(self.client.get(scan), self.batch.get_absolute_url())
        self.client.logout()
        self.assertRedirects(self.client.get(scan), self.species.get_absolute_url())

    def test_formula_text_is_defused_in_export(self):
        customer = Customer.objects.create(name="=1+1")
        services.sell({self.batch.pk: 1}, self.staff, customer=customer)
        self.client.force_login(self.manager)
        self.assertContains(self.client.get(reverse("sales_csv")), ",'=1+1,")


class PageTests(TestCase):
    def test_every_page_renders_empty_and_with_sample_data(self):
        manager = get_user_model().objects.create_user("m", password="x", is_staff=True, is_superuser=True)
        self.client.force_login(manager)
        names = ["home", "today", "sell", "batches", "batch_add", "species", "species_add", "orders",
                 "customers", "reports", "sales_csv", "inventory", "inventory_add", "staff", "staff_add", "attendance", "payroll"]
        for name in names:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, f"empty {name}")
        call_command("seed_demo", password="sample-pass", verbosity=0, stdout=open("/dev/null", "w"))
        batch, order = Batch.objects.first(), Order.objects.first()
        urls = [reverse(n) for n in names] + [
            reverse("batch", args=[batch.code]), reverse("batch_label", args=[batch.code]), order.get_absolute_url(),
            reverse("reports") + "?days=365", reverse("batches") + "?q=rose&stage=ready&location=1"]
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 200, url)
        for b in Batch.objects.all():
            self.assertEqual(b.quantity, b.events.aggregate(n=Sum("delta"))["n"])

    def test_demo_visitor_can_explore_but_not_manage_logins(self):
        call_command("seed_demo", password="open", visitor=True, verbosity=0, stdout=open("/dev/null", "w"))
        self.assertNotContains(self.client.get(reverse("login")), "Open the demo")
        with self.settings(DEMO_PASSWORD="open"):
            self.assertContains(self.client.get(reverse("login")), "Open the demo")
            self.client.post(reverse("login"), {"username": "demo", "password": "open"})
            for url in (reverse("today"), reverse("payroll"), reverse("reports"), "/admin/", "/admin/nursery/location/add/"):
                self.assertContains(self.client.get(url), "", msg_prefix=url)
        for url in ("/admin/auth/user/", "/admin/auth/user/add/", "/admin/nursery/customer/1/delete/"):
            self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_start_batch_form(self):
        self.client.force_login(get_user_model().objects.create_user("s", password="x"))
        species = Species.objects.create(name="Fern", form="fern", price=5)
        bench = Location.objects.create(name="A")
        self.client.post(reverse("batch_add"), {
            "species": species.pk, "quantity": 12, "location": bench.pk, "stage": "propagation",
            "started_on": "2026-12-01", "unit_cost": "1.50"})
        batch = Batch.objects.get()
        self.assertEqual((batch.quantity, batch.code), (12, f"FER-2649-{batch.pk}"))
