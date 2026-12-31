import random
import secrets
from datetime import datetime, time, timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from nursery import payroll, services
from nursery.models import Advance, Batch, Customer, Location, Species, StaffMember, Stage, Supply, Task

# name, botanical, habit, bloom, light, water days, price, cost, care
PLANTS = [
    ("Monstera", "Monstera deliciosa", "broadleaf", "", "indirect", 5, 950, 310,
     "Water when the top few centimetres of soil feel dry. Give it something to climb and wipe the leaves now and then."),
    ("Boston fern", "Nephrolepis exaltata", "fern", "", "indirect", 2, 420, 120,
     "Keep the soil evenly moist and the air humid. Brown tips usually mean it is too dry."),
    ("Snake plant", "Dracaena trifasciata", "blade", "", "low", 10, 550, 160,
     "Let the soil dry out fully between waterings. It copes with low light and forgetful owners."),
    ("Echeveria", "Echeveria elegans", "rosette", "", "sun", 9, 280, 70,
     "Give it your sunniest spot. Water deeply, then wait until the soil is completely dry."),
    ("Marigold", "Tagetes erecta", "flower", "orange", "sun", 2, 60, 14,
     "Plant in full sun. Pinch off spent flowers and it will keep blooming."),
    ("Rose", "Rosa × hybrida", "flower", "pink", "sun", 3, 480, 150,
     "At least six hours of sun. Water at the base, not on the leaves, to avoid black spot."),
    ("Lemon", "Citrus × limon", "tree", "", "sun", 4, 1200, 420,
     "Full sun and free-draining soil. Feed through the growing season and protect from frost."),
    ("Areca palm", "Dypsis lutescens", "fern", "", "indirect", 4, 1400, 520,
     "Bright room, away from harsh midday sun. Water when the surface dries."),
    ("Weeping fig", "Ficus benjamina", "tree", "", "indirect", 5, 1100, 380,
     "Pick a bright place and leave it there. It drops leaves when it is moved."),
    ("Petunia", "Petunia × atkinsiana", "flower", "violet", "sun", 2, 80, 18,
     "Sun and regular water. Trim leggy stems back by half to bring on fresh flowers."),
]

# name, category, unit, opening count, low level, cost of one
SUPPLIES = [
    ("Plastic pots, 6 inch", "pots", "pieces", 1200, 400, 9),
    ("Seedling trays", "pots", "pieces", 60, 80, 45),
    ("Potting compost", "soil", "bags", 42, 15, 380),
    ("NPK 19-19-19", "feed", "kg", 18, 5, 210),
    ("Neem oil", "pest", "litres", 3, 4, 650),
    ("Carry bags", "packing", "pieces", 900, 200, 4),
]

# name, job, paid by, rate
STAFF = [
    ("Sample Gardener", "Gardener", "monthly", 24000),
    ("Sample Shop Assistant", "Shop assistant", "monthly", 21000),
    ("Sample Day Worker", "Potting and lifting", "daily", 900),
]


class Command(BaseCommand):
    help = "Fill an empty database with sample plants, batches and sales, plus a manager login."

    def add_arguments(self, parser):
        parser.add_argument("--username", default="demo")
        parser.add_argument("--password", help="Generated and printed if left out.")
        parser.add_argument("--visitor", action="store_true",
                            help="For a public demo: a manager who can't delete records or manage logins.")

    @transaction.atomic
    def handle(self, *args, username, password, visitor=False, **options):
        User = get_user_model()
        if Species.objects.exists() or User.objects.filter(username=username).exists():
            raise CommandError("This database already has data. Sample data is only for an empty one.")
        password = password or secrets.token_urlsafe(9)
        user = User.objects.create_user(username, password=password, is_staff=True, is_superuser=not visitor)
        if visitor:
            user.user_permissions.set(Permission.objects.filter(content_type__app_label="nursery").filter(
                Q(codename__startswith="view_")
                | Q(codename__in=[f"{do}_{what}" for do in ("add", "change")
                                  for what in ("location", "customer", "species", "task")])))
        rnd = random.Random(7)
        now, date = timezone.now(), timezone.localdate()

        def at(days_ago):
            moment = datetime.combine(date - timedelta(days=days_ago), time(rnd.randint(9, 17), rnd.randint(0, 59)))
            return min(timezone.make_aware(moment), now)

        mist, shade, tunnel, shop = [Location.objects.create(name=n, capacity=c) for n, c in [
            ("Mist house", 1600), ("Shade house", 1100), ("Polytunnel", 900), ("Shop floor", 1400)]]
        customers = [Customer.objects.create(name=n, is_trade=t) for n, t in [
            ("Sample Landscaping", True), ("Sample Café", True), ("Sample Resident", False)]]

        for i, (name, botanical, form, bloom, light, days, price, cost, care) in enumerate(PLANTS):
            species = Species.objects.create(
                name=name, botanical_name=botanical, form=form, bloom=bloom, light=light,
                water_every_days=days, price=price, care=care, reorder_level=25)
            stages = [Stage.READY, Stage.PROPAGATION if i % 2 else Stage.GROWING]
            if i % 3 == 0:
                stages.append(Stage.PROPAGATION)
            for stage in stages:
                age = {Stage.READY: rnd.randint(70, 88), Stage.GROWING: rnd.randint(35, 60),
                       Stage.PROPAGATION: rnd.randint(4, 24)}[stage]
                late = rnd.choice([-1, -1, -2, -1, 0, 0, 1, 2])
                batch = Batch(
                    species=species, location=mist, unit_cost=cost, source="Sample seed lot",
                    started_on=date - timedelta(days=age),
                    last_watered_on=min(date, date - timedelta(days=days + late)))
                size = rnd.randint(90, 230)
                services.start_batch(batch, size, user, when=at(age))
                services.record_loss(batch, max(1, int(size * rnd.uniform(.05, .17))),
                                     rnd.choice(["disease", "dry", "wet"]), user, when=at(max(1, age - 3)))
                if stage != Stage.PROPAGATION:
                    services.change_stage(batch, Stage.GROWING, user, when=at(age - 28))
                    services.move_batch(batch, rnd.choice([shade, tunnel]), user, when=at(age - 28))
                    services.record_loss(batch, max(1, int(size * rnd.uniform(.02, .09))),
                                         rnd.choice(["pest", "disease", "weather"]), user, when=at(age - 32))
                if stage == Stage.READY:
                    services.change_stage(batch, Stage.READY, user, when=at(age - 36))
                    services.move_batch(batch, shop, user, when=at(age - 36))
                    services.record_loss(batch, rnd.randint(1, 6), rnd.choice(["damage", "unsold"]), user, when=at(2))

        for days_ago in range(33, -1, -1):
            weekend = (date - timedelta(days=days_ago)).weekday() >= 5
            for _ in range(rnd.randint(2, 4) if weekend else rnd.randint(0, 2)):
                stock = list(Batch.objects.sellable().filter(quantity__gt=8))
                chosen = rnd.sample(stock, min(len(stock), rnd.randint(1, 3)))
                if not chosen:
                    continue
                customer = rnd.choice([None, None, None, *customers])
                payment = "credit" if customer and customer.is_trade else rnd.choice(["cash", "digital"])
                order = services.sell({b.pk: rnd.randint(1, 5) for b in chosen}, user,
                                      customer=customer, payment=payment, when=at(days_ago))
                if payment == "credit" and days_ago > 10:
                    order.paid_at = at(days_ago - 7)
                    order.save(update_fields=["paid_at"])

        for title, due in [("Mix potting compost", 0), ("Check polytunnel vents", -1), ("Pot up marigold plugs", 2)]:
            Task.objects.create(title=title, due_on=date + timedelta(days=due))

        for name, category, unit, opening, low, cost in SUPPLIES:
            supply = Supply(name=name, category=category, unit=unit, low_level=low, unit_cost=cost)
            services.add_supply(supply, opening, user)
            services.use_supply(supply, max(1, opening // 20), user, note="Potting")

        last_month = payroll.previous_month(date.replace(day=1))
        people = [StaffMember.objects.create(name=n, job=j, pay_type=p, rate=r, started_on=last_month)
                  for n, j, p, r in STAFF]
        for n in range((date - last_month).days + 1):
            day = last_month + timedelta(days=n)
            if day.weekday() != 5:  # Saturday is the weekly day off in Nepal.
                payroll.mark_attendance(
                    day, {p.pk: rnd.choices(["present", "half", "absent"], [18, 1, 1])[0] for p in people}, user)
        Advance.objects.create(staff=people[0], amount=3000, given_on=date, user=user)
        for person in people[:2]:
            payroll.pay(person, last_month, user, seen=payroll.draft_for(person, last_month).earned)
        self.stdout.write(self.style.SUCCESS(f"Sample data ready. Log in as {username} / {password}"))
