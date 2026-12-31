from django.contrib.auth import views as auth
from django.urls import path

from .views import batches, inventory, public, sales, staff, work

urlpatterns = [
    # Public
    path("", public.home, name="home"),
    path("plants/<slug:slug>/", public.plant, name="plant"),
    path("b/<str:code>/", public.scan, name="scan"),
    path("login/", auth.LoginView.as_view(redirect_authenticated_user=True), name="login"),
    path("logout/", auth.LogoutView.as_view(), name="logout"),
    # Work
    path("app/", work.today, name="today"),
    path("app/tasks/add/", work.task_add, name="task_add"),
    path("app/tasks/<int:pk>/done/", work.task_done, name="task_done"),
    path("app/reports/", work.reports_page, name="reports"),
    path("app/reports/sales.csv", work.sales_csv, name="sales_csv"),
    path("app/species/", work.species_list, name="species"),
    path("app/species/add/", work.species_edit, name="species_add"),
    path("app/species/<int:pk>/", work.species_edit, name="species_edit"),
    # Batches
    path("app/batches/", batches.index, name="batches"),
    path("app/batches/add/", batches.add, name="batch_add"),
    path("app/batches/<str:code>/", batches.detail, name="batch"),
    path("app/batches/<str:code>/label/", batches.label, name="batch_label"),
    path("app/batches/<str:code>/water/", batches.water, name="batch_water"),
    path("app/batches/<str:code>/<str:action>/", batches.act, name="batch_act"),
    # Sales
    path("app/sell/", sales.sell, name="sell"),
    path("app/orders/", sales.orders, name="orders"),
    path("app/orders/<int:pk>/", sales.order, name="order"),
    path("app/orders/<int:pk>/paid/", sales.mark_paid, name="order_paid"),
    path("app/orders/<int:pk>/void/", sales.void, name="order_void"),
    path("app/customers/", sales.customers, name="customers"),
    # Inventory
    path("app/inventory/", inventory.index, name="inventory"),
    path("app/inventory/add/", inventory.add, name="inventory_add"),
    path("app/inventory/<int:pk>/", inventory.detail, name="inventory_item"),
    path("app/inventory/<int:pk>/edit/", inventory.edit, name="inventory_edit"),
    path("app/inventory/<int:pk>/<str:action>/", inventory.act, name="inventory_act"),
    # Staff and pay
    path("app/staff/", staff.index, name="staff"),
    path("app/staff/add/", staff.edit, name="staff_add"),
    path("app/staff/<int:pk>/", staff.detail, name="staff_person"),
    path("app/staff/<int:pk>/edit/", staff.edit, name="staff_edit"),
    path("app/staff/<int:pk>/advance/", staff.advance_add, name="staff_advance"),
    path("app/staff/<int:pk>/pay/<str:month>/", staff.pay, name="payroll_pay"),
    path("app/advances/<int:pk>/void/", staff.advance_void, name="staff_advance_void"),
    path("app/attendance/", staff.attendance, name="attendance"),
    path("app/payroll/", staff.payroll_page, name="payroll"),
    path("app/payroll/<int:pk>/", staff.slip, name="payroll_slip"),
    path("app/payroll/<int:pk>/void/", staff.slip_void, name="payroll_void"),
]
