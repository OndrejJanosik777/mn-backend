from django.contrib import admin
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html

from .notifications import deliver
from .models import Absence, Appointment, Customer, OpeningHours, Treatment


class DateRangeFilter(admin.SimpleListFilter):
    title = "Zeitraum"
    parameter_name = "zeitraum"

    def lookups(self, request, model_admin):
        return [("today", "Heute"), ("upcoming", "Laufend und bevorstehend"), ("past", "Vergangen")]

    def queryset(self, request, queryset):
        now = timezone.now()
        if self.value() == "today":
            return queryset.filter(starts_at__date=timezone.localdate(now))
        if self.value() == "upcoming":
            return queryset.filter(ends_at__gt=now)
        if self.value() == "past":
            return queryset.filter(ends_at__lte=now)
        return queryset


@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    list_display = ("starts_at", "ends_at", "customer", "treatment", "status", "mail_status")
    list_display_links = ("starts_at", "customer")
    list_filter = ("status", "mail_status", DateRangeFilter, "treatment")
    date_hierarchy = "starts_at"
    search_fields = ("customer__first_name", "customer__last_name", "customer__email",
                     "customer__phone", "treatment__name")
    search_help_text = "Name, E-Mail, Telefon oder Behandlung"
    list_select_related = ("customer", "treatment")
    autocomplete_fields = ("customer",)
    readonly_fields = ("ends_at", "mail_status", "created_at", "updated_at")
    fields = ("customer", "treatment", "starts_at", "ends_at", "status", "mail_status", "created_at", "updated_at")
    list_per_page = 30

    actions = ["retry_mail"]

    @admin.action(description="Ausstehende oder fehlgeschlagene E-Mail erneut versuchen", permissions=["change"])
    def retry_mail(self, request, queryset):
        if queryset.count() != 1:
            self.message_user(request, "Bitte genau einen Termin auswählen.", level="warning")
            return
        booking = queryset.get()
        if not booking.mail_event or booking.starts_at <= timezone.now():
            self.message_user(request, "Keine ausstehende Nachricht für diesen Termin.", level="warning")
            return
        deliver(booking.pk, booking.mail_event)
        booking.refresh_from_db()
        self.message_user(request, booking.get_mail_status_display())

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        if "treatment" in form.base_fields:
            # Keep an existing reservation editable after its treatment was retired.
            choices = Q(active=True)
            if obj:
                choices |= Q(pk=obj.treatment_id)
            form.base_fields["treatment"].queryset = Treatment.objects.filter(choices).order_by("name", "duration_minutes")
        if "starts_at" in form.base_fields:
            form.base_fields["starts_at"].help_text = (
                "Schweizer Zeit, jeweils zur Viertelstunde. Das Ende wird beim Speichern berechnet."
            )
        if "status" in form.base_fields:
            form.base_fields["status"].help_text = (
                "Angefragte und bestätigte Termine blockieren den Zeitraum. "
                "Anfragen, Bestätigungen und Stornierungen zukünftiger Termine lösen eine E-Mail aus."
            )
        return form

    def has_delete_permission(self, request, obj=None):
        # Preserve reservation history. Use the cancellation status instead.
        return False


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ("last_name", "first_name", "email", "phone")
    list_display_links = ("last_name", "first_name")
    search_fields = ("first_name", "last_name", "email", "phone")
    search_help_text = "Name, E-Mail oder Telefon"

    def get_list_display(self, request):
        columns = super().get_list_display(request)
        if request.user.has_perm("appointments.view_appointment"):
            return (*columns, "history")
        return columns

    @admin.display(description="Terminreservationen")
    def history(self, obj):
        url = reverse("admin:appointments_appointment_changelist")
        return format_html('<a href="{}?customer__id__exact={}">Termine anzeigen</a>', url, obj.pk)


@admin.register(Treatment)
class TreatmentAdmin(admin.ModelAdmin):
    list_display = ("name", "duration_minutes", "price_chf", "active")
    list_filter = ("active", "duration_minutes")
    search_fields = ("name", "description")
    ordering = ("name", "duration_minutes")


@admin.register(OpeningHours)
class OpeningHoursAdmin(admin.ModelAdmin):
    list_display = ("weekday", "opens_at", "closes_at")
    list_filter = ("weekday",)


@admin.register(Absence)
class AbsenceAdmin(admin.ModelAdmin):
    list_display = ("starts_at", "ends_at", "reason")
    list_filter = ("reason", DateRangeFilter)
    date_hierarchy = "starts_at"
