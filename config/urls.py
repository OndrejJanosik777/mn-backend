from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

from .views import health

admin.site.site_header = "Medicina Naturalis"
admin.site.site_title = "Praxisverwaltung"

urlpatterns = [
    path("", RedirectView.as_view(pattern_name="health")),
    path("admin/", admin.site.urls),
    path("api/", include("appointments.urls")),
    path("api/health/", health, name="health"),
]
