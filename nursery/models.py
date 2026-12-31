import uuid
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify

ZERO = Decimal("0")


class Stage(models.TextChoices):
    PROPAGATION = "propagation", "Propagation"
    GROWING = "growing", "Growing on"
    READY = "ready", "Ready to sell"


class Species(models.Model):
    class Form(models.TextChoices):
        """Growth habit. Also picks the illustration the plant engine draws."""
        BROADLEAF = "broadleaf", "Broadleaf foliage"
        FERN = "fern", "Fern or palm"
        BLADE = "blade", "Upright blades"
        ROSETTE = "rosette", "Succulent rosette"
        FLOWER = "flower", "Flowering"
        TREE = "tree", "Tree or shrub"

    class Light(models.TextChoices):
        LOW = "low", "Low light"
        INDIRECT = "indirect", "Bright, indirect light"
        SUN = "sun", "Full sun"

    class Bloom(models.TextChoices):
        YELLOW = "yellow", "Yellow"
        ORANGE = "orange", "Orange"
        PINK = "pink", "Pink"
        RED = "red", "Red"
        VIOLET = "violet", "Violet"
        WHITE = "white", "White"

    name = models.CharField(max_length=80, unique=True)
    botanical_name = models.CharField(max_length=120, blank=True)
    slug = models.SlugField(max_length=90, unique=True, editable=False)
    form = models.CharField("growth habit", max_length=12, choices=Form)
    bloom = models.CharField("flower colour", max_length=10, choices=Bloom, blank=True)
    light = models.CharField(max_length=10, choices=Light, default=Light.INDIRECT)
    water_every_days = models.PositiveSmallIntegerField(
        "water every (days)", default=3, validators=[MinValueValidator(1)])
    price = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(ZERO)])
    reorder_level = models.PositiveIntegerField(
        "low stock level", default=10, help_text="Warn when fewer than this many are ready to sell.")
    care = models.TextField("care advice", blank=True, help_text="Shown to customers who scan the plant's label.")
    is_listed = models.BooleanField("show on public website", default=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "species"

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name) or "plant"
            slug, n = base, 2
            while Species.objects.filter(slug=slug).exists():
                slug, n = f"{base}-{n}", n + 1
            self.slug = slug
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("plant", args=[self.slug])


class Location(models.Model):
    name = models.CharField(max_length=60, unique=True)
    capacity = models.PositiveIntegerField(default=500, help_text="How many plants fit here.")

    class Meta:
        ordering = ["pk"]

    def __str__(self):
        return self.name


class BatchQuerySet(models.QuerySet):
    def active(self):
        return self.filter(quantity__gt=0)

    def sellable(self):
        return self.active().filter(stage=Stage.READY)


class Batch(models.Model):
    """Plants of one species started together. The unit of tracking.

    `quantity` is a running total of BatchEvent.delta. Change it only through
    nursery.services, which writes both together.
    """
    code = models.CharField(max_length=30, unique=True, editable=False)
    species = models.ForeignKey(Species, on_delete=models.PROTECT, related_name="batches")
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="batches")
    parent = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="children")
    stage = models.CharField(max_length=12, choices=Stage, default=Stage.PROPAGATION)
    quantity = models.PositiveIntegerField(default=0, editable=False)
    unit_cost = models.DecimalField(
        "cost per plant", max_digits=10, decimal_places=2, default=ZERO, validators=[MinValueValidator(ZERO)])
    source = models.CharField(max_length=120, blank=True, help_text="Supplier, seed lot or mother plant.")
    started_on = models.DateField(default=timezone.localdate)
    last_watered_on = models.DateField(default=timezone.localdate)

    objects = BatchQuerySet.as_manager()

    class Meta:
        ordering = ["-started_on", "-pk"]
        verbose_name_plural = "batches"

    def __str__(self):
        return f"{self.code} {self.species}"

    def get_absolute_url(self):
        return reverse("batch", args=[self.code])

    @property
    def age_days(self):
        return (timezone.localdate() - self.started_on).days

    @property
    def water_due_on(self):
        return self.last_watered_on + timedelta(days=self.species.water_every_days)

    @property
    def days_overdue(self):
        """0 on the due date, positive when late, negative when not due yet."""
        return (timezone.localdate() - self.water_due_on).days

    @property
    def needs_water(self):
        return self.quantity > 0 and self.days_overdue >= 0

    # Inputs for the plant engine: the drawing shows real state.
    @property
    def grow(self):
        return {Stage.PROPAGATION: 0.4, Stage.GROWING: 0.7, Stage.READY: 1}[Stage(self.stage)]

    @property
    def droop(self):
        return min(1, 0.45 + 0.2 * self.days_overdue) if self.needs_water else 0


class BatchEvent(models.Model):
    """Append-only history of a batch. Corrections are new events, not edits."""
    class Kind(models.TextChoices):
        START = "start", "Started"
        LOSS = "loss", "Loss"
        SALE = "sale", "Sold"
        RETURN = "return", "Sale voided"
        SPLIT_OUT = "split_out", "Split off"
        SPLIT_IN = "split_in", "Split from parent"
        COUNT = "count", "Stock count"
        STAGE = "stage", "Stage changed"
        MOVE = "move", "Moved"
        WATER = "water", "Watered"

    class Reason(models.TextChoices):
        DISEASE = "disease", "Disease"
        PEST = "pest", "Pests"
        DRY = "dry", "Dried out"
        WET = "wet", "Overwatered"
        WEATHER = "weather", "Heat or cold"
        DAMAGE = "damage", "Damaged"
        UNSOLD = "unsold", "Unsold, past its best"
        OTHER = "other", "Other"

    batch = models.ForeignKey(Batch, on_delete=models.PROTECT, related_name="events")
    kind = models.CharField(max_length=10, choices=Kind)
    delta = models.IntegerField(default=0)
    stage = models.CharField(max_length=12, choices=Stage)
    reason = models.CharField(max_length=10, choices=Reason, blank=True)
    note = models.CharField(max_length=200, blank=True)
    order = models.ForeignKey("Order", on_delete=models.PROTECT, null=True, blank=True, related_name="events")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-at", "-pk"]
        indexes = [models.Index(fields=["kind", "at"])]


class Task(models.Model):
    title = models.CharField(max_length=120)
    due_on = models.DateField(default=timezone.localdate)
    batch = models.ForeignKey(Batch, on_delete=models.SET_NULL, null=True, blank=True, related_name="tasks")
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="nursery_tasks")
    done_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ["due_on", "pk"]

    def __str__(self):
        return self.title

    @property
    def is_late(self):
        return self.done_at is None and self.due_on < timezone.localdate()


class Customer(models.Model):
    name = models.CharField(max_length=100)
    phone = models.CharField(max_length=30, blank=True)
    is_trade = models.BooleanField("trade customer", default=False, help_text="Landscaper, shop or reseller.")
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Order(models.Model):
    class Payment(models.TextChoices):
        CASH = "cash", "Cash"
        DIGITAL = "digital", "Card or wallet"
        CREDIT = "credit", "On account"

    # Created with the sale form, so a double tap cannot sell twice.
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, null=True, blank=True, related_name="orders")
    payment = models.CharField(max_length=10, choices=Payment, default=Payment.CASH)
    discount = models.DecimalField(max_digits=10, decimal_places=2, default=ZERO)
    total = models.DecimalField(max_digits=12, decimal_places=2, default=ZERO)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    voided_at = models.DateTimeField(null=True, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return self.number

    @property
    def number(self):
        return f"S-{self.pk:05d}"

    @property
    def subtotal(self):
        return self.total + self.discount

    @property
    def is_owed(self):
        return self.paid_at is None and self.voided_at is None

    def get_absolute_url(self):
        return reverse("order", args=[self.pk])


class OrderLine(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="lines")
    batch = models.ForeignKey(Batch, on_delete=models.PROTECT, related_name="lines")
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    # Copied at the time of sale so later price changes don't rewrite history.
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    unit_cost = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="line_quantity_positive"),
        ]

    @property
    def total(self):
        return self.quantity * self.unit_price


# --- Inventory: things the nursery uses, as opposed to plants it grows --------

class Supply(models.Model):
    """`quantity` is a running total of SupplyMove.delta. Change it only through nursery.services."""
    class Category(models.TextChoices):
        POTS = "pots", "Pots and trays"
        SOIL = "soil", "Soil and compost"
        FEED = "feed", "Fertiliser"
        PEST = "pest", "Pest control"
        SEED = "seed", "Seeds and cuttings"
        TOOLS = "tools", "Tools"
        PACKING = "packing", "Packing"
        OTHER = "other", "Other"

    name = models.CharField(max_length=80, unique=True)
    category = models.CharField(max_length=10, choices=Category, default=Category.OTHER)
    unit = models.CharField("counted in", max_length=20, default="pieces", help_text="For example pieces, kg, bags or litres.")
    quantity = models.DecimalField(max_digits=12, decimal_places=2, default=ZERO, editable=False)
    low_level = models.DecimalField(
        "low stock level", max_digits=12, decimal_places=2, default=ZERO, validators=[MinValueValidator(ZERO)],
        help_text="Warn when there is less than this. Use 0 for no warning.")
    unit_cost = models.DecimalField(
        "cost of one", max_digits=10, decimal_places=2, default=ZERO, validators=[MinValueValidator(ZERO)],
        help_text="Cost of one piece, kg, bag and so on.")
    supplier = models.CharField(max_length=120, blank=True, help_text="Name and phone, so anyone can reorder.")

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "supplies"

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("inventory_item", args=[self.pk])

    @property
    def is_low(self):
        return self.quantity < self.low_level

    @property
    def value(self):
        return self.quantity * self.unit_cost


class SupplyMove(models.Model):
    """Append-only history of a supply."""
    class Kind(models.TextChoices):
        RECEIVE = "receive", "Received"
        USE = "use", "Used"
        COUNT = "count", "Stock count"

    supply = models.ForeignKey(Supply, on_delete=models.PROTECT, related_name="moves")
    kind = models.CharField(max_length=10, choices=Kind)
    delta = models.DecimalField(max_digits=12, decimal_places=2)
    note = models.CharField(max_length=200, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-at", "-pk"]


# --- Staff and pay. The rules live in nursery.payroll ------------------------

class PayType(models.TextChoices):
    MONTHLY = "monthly", "Monthly salary"
    DAILY = "daily", "Daily wage"


class StaffMember(models.Model):
    name = models.CharField(max_length=100)
    job = models.CharField(max_length=80, blank=True, help_text="For example gardener, driver or shop assistant.")
    phone = models.CharField(max_length=30, blank=True)
    pay_type = models.CharField("paid by", max_length=10, choices=PayType, default=PayType.MONTHLY)
    rate = models.DecimalField(
        "pay", max_digits=10, decimal_places=2, validators=[MinValueValidator(ZERO)],
        help_text="Per month for a salary, per day for a daily wage. A change applies to every month not yet paid.")
    started_on = models.DateField("first day", default=timezone.localdate)
    ended_on = models.DateField("last day", null=True, blank=True, help_text="Fill this in only when they leave.")
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="staff_member",
        verbose_name="login", help_text="Only if they use this app. Logins are created under Setup.")

    class Meta:
        ordering = ["name", "pk"]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("staff_person", args=[self.pk])

    @property
    def has_left(self):
        return self.ended_on is not None and self.ended_on < timezone.localdate()


class Attendance(models.Model):
    class Status(models.TextChoices):
        PRESENT = "present", "Present"
        HALF = "half", "Half day"
        LEAVE = "leave", "Paid leave"
        ABSENT = "absent", "Absent"

    staff = models.ForeignKey(StaffMember, on_delete=models.PROTECT, related_name="attendance")
    date = models.DateField(db_index=True)
    status = models.CharField(max_length=10, choices=Status)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        ordering = ["-date"]
        constraints = [models.UniqueConstraint(fields=["staff", "date"], name="one_mark_per_day")]


class Advance(models.Model):
    """Pay handed over early. Taken back through Payslip.advance_taken."""
    staff = models.ForeignKey(StaffMember, on_delete=models.PROTECT, related_name="advances")
    amount = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    given_on = models.DateField("date", default=timezone.localdate)
    note = models.CharField(max_length=200, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    voided_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ["-given_on", "-pk"]


class Payslip(models.Model):
    """One person's pay for one month, copied at the time so later changes don't rewrite it."""
    class Method(models.TextChoices):
        CASH = "cash", "Cash"
        BANK = "bank", "Bank transfer"
        WALLET = "wallet", "Mobile wallet"

    staff = models.ForeignKey(StaffMember, on_delete=models.PROTECT, related_name="payslips")
    month = models.DateField(help_text="First day of the month.")
    pay_type = models.CharField(max_length=10, choices=PayType)
    rate = models.DecimalField(max_digits=10, decimal_places=2)
    present = models.PositiveSmallIntegerField(default=0)
    half = models.PositiveSmallIntegerField(default=0)
    leave = models.PositiveSmallIntegerField(default=0)
    absent = models.PositiveSmallIntegerField(default=0)
    days_paid = models.DecimalField(max_digits=4, decimal_places=1)
    earned = models.DecimalField(max_digits=12, decimal_places=2)
    bonus = models.DecimalField(max_digits=10, decimal_places=2, default=ZERO)
    deduction = models.DecimalField(max_digits=10, decimal_places=2, default=ZERO)
    advance_taken = models.DecimalField(max_digits=10, decimal_places=2, default=ZERO)
    net = models.DecimalField(max_digits=12, decimal_places=2)
    method = models.CharField(max_length=10, choices=Method, default=Method.CASH)
    note = models.CharField(max_length=200, blank=True)
    paid_at = models.DateTimeField(default=timezone.now)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    voided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-month", "-pk"]
        constraints = [
            models.UniqueConstraint(fields=["staff", "month"], condition=Q(voided_at=None), name="paid_once_a_month"),
            models.CheckConstraint(condition=Q(net__gte=0), name="net_pay_not_negative"),
        ]

    @property
    def number(self):
        return f"P-{self.pk:05d}"

    def get_absolute_url(self):
        return reverse("payroll_slip", args=[self.pk])
