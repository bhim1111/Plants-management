from django.conf import settings
from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("nursery.urls")),
]
if settings.DEMO_PASSWORD:
    # Everyone shares one demo login, so nobody may change its password.
    urlpatterns.insert(0, path("admin/password_change/", RedirectView.as_view(pattern_name="today")))
