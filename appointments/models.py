from datetime import timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import connection, models, transaction
from django.db.models import F, Q
from django.utils import timezone

ZURICH = ZoneInfo("Europe/Zurich")


class ValidatedModel(models.Model):
    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        with transaction.atomic():
            if connection.vendor == "postgresql" and isinstance(self, (Period, OpeningHours)):
                # A single calendar: lock even when no overlapping row exists yet.
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_advisory_xact_lock(674121, 1)")
            self.full_clean()
            return super().save(*args, **kwargs)


class Customer(ValidatedModel):
    first_name = models.CharField("Vorname", max_length=80)
    last_name = models.CharField("Nachname", max_length=80)
    email = models.EmailField("E-Mail", db_index=True)
    phone = models.CharField("Telefon", max_length=32, blank=True)

    class Meta:
        verbose_name = "Kunde"
        verbose_name_plural = "Kunden"
        ordering = ["last_name", "first_name"]

    def __str__(self):
        return f"{self.first_name} {self.last_name}"


class Treatment(ValidatedModel):
    name = models.CharField("Behandlung", max_length=120)
    duration_minutes = models.PositiveSmallIntegerField("Dauer in Minuten", validators=[MinValueValidator(1)])
    price_chf = models.DecimalField("Preis in CHF", max_digits=8, decimal_places=2,
                                    blank=True, null=True, validators=[MinValueValidator(0)])
    description = models.TextField("Beschreibung", blank=True)
    active = models.BooleanField("Buchbar", default=True)

    class Meta:
        verbose_name = "Behandlung"
        verbose_name_plural = "Behandlungen"
        constraints = [
            models.UniqueConstraint(fields=["name", "duration_minutes"], name="unique_treatment_duration"),
            models.CheckConstraint(condition=Q(duration_minutes__gt=0), name="positive_duration"),
        ]

    def __str__(self):
        return f"{self.name} ({self.duration_minutes} Min.)"


class OpeningHours(ValidatedModel):
    class Weekday(models.IntegerChoices):
        MON = 0, "Montag"
        TUE = 1, "Dienstag"
        WED = 2, "Mittwoch"
        THU = 3, "Donnerstag"
        FRI = 4, "Freitag"
        SAT = 5, "Samstag"
        SUN = 6, "Sonntag"

    weekday = models.PositiveSmallIntegerField("Wochentag", choices=Weekday)
    opens_at = models.TimeField("Von")
    closes_at = models.TimeField("Bis")

    class Meta:
        verbose_name = "Öffnungszeit"
        verbose_name_plural = "Öffnungszeiten"
        ordering = ["weekday", "opens_at"]
        constraints = [
            models.CheckConstraint(condition=Q(opens_at__lt=F("closes_at")), name="opening_order"),
            models.CheckConstraint(condition=Q(weekday__lte=6), name="valid_weekday"),
        ]

    def clean(self):
        if self.opens_at and self.closes_at and OpeningHours.objects.exclude(pk=self.pk).filter(
            weekday=self.weekday, opens_at__lt=self.closes_at, closes_at__gt=self.opens_at
        ).exists():
            raise ValidationError("Die Öffnungszeiten überschneiden sich.")

    def __str__(self):
        return f"{self.get_weekday_display()} {self.opens_at:%H:%M}–{self.closes_at:%H:%M}"


class Period(ValidatedModel):
    starts_at = models.DateTimeField("Beginn", db_index=True)
    ends_at = models.DateTimeField("Ende")

    class Meta:
        abstract = True
        constraints = [
            models.CheckConstraint(condition=Q(starts_at__lt=F("ends_at")), name="%(class)s_time_order"),
        ]

    def overlaps(self, queryset, gap=timedelta()):
        return queryset.filter(
            starts_at__lt=self.ends_at + gap, ends_at__gt=self.starts_at - gap
        ).exists()


class Absence(Period):
    class Reason(models.TextChoices):
        HOLIDAY = "holiday", "Ferien"
        SICK = "sick", "Krankheit"
        CLOSED = "closed", "Praxis geschlossen"
        OTHER = "other", "Sonstiges"

    reason = models.CharField("Grund", max_length=16, choices=Reason, default=Reason.CLOSED)

    class Meta(Period.Meta):
        verbose_name = "Abwesenheit"
        verbose_name_plural = "Abwesenheiten"
        ordering = ["starts_at"]

    def clean(self):
        if self.starts_at and self.ends_at and self.overlaps(Appointment.blocking()):
            raise ValidationError("Im Zeitraum liegen offene oder bestätigte Termine.")

    def __str__(self):
        return f"{self.get_reason_display()} ab {timezone.localtime(self.starts_at, ZURICH):%d.%m.%Y %H:%M}"


class Appointment(Period):
    class Status(models.TextChoices):
        PENDING = "pending", "Angefragt"
        CONFIRMED = "confirmed", "Bestätigt"
        CANCELLED = "cancelled", "Storniert"

    class MailStatus(models.TextChoices):
        NONE = "none", "Keine E-Mail vorgesehen"
        PENDING = "pending", "Versand ausstehend"
        ACCEPTED = "accepted", "Von Resend angenommen"
        BLOCKED = "blocked", "Testabsender oder Konfiguration prüfen"
        FAILED = "failed", "Versand nicht bestätigt"

    mail_status = models.CharField("E-Mail-Versand", max_length=12, choices=MailStatus,
                                   default=MailStatus.NONE, editable=False)
    mail_event = models.UUIDField(null=True, editable=False)
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="appointments", verbose_name="Kunde")
    treatment = models.ForeignKey(Treatment, on_delete=models.PROTECT, related_name="appointments", verbose_name="Behandlung")
    status = models.CharField("Status", max_length=12, choices=Status, default=Status.PENDING)
    ends_at = models.DateTimeField("Ende", editable=False)
    created_at = models.DateTimeField("Erstellt", auto_now_add=True)
    updated_at = models.DateTimeField("Geändert", auto_now=True)

    class Meta(Period.Meta):
        verbose_name = "Terminreservation"
        verbose_name_plural = "Terminreservationen"
        ordering = ["starts_at"]

    @transaction.atomic
    def save(self, *args, **kwargs):
        from .notifications import deliver

        fields = kwargs.get("update_fields")
        if fields is not None and not fields:
            return
        previous = Appointment.objects.select_for_update().filter(pk=self.pk).first() if self.pk else None
        if previous:
            self.mail_status, self.mail_event = previous.mail_status, previous.mail_event
        if fields:
            fields = set(fields) | {"updated_at", "mail_event", "mail_status"}
            if fields.intersection({"starts_at", "treatment", "treatment_id"}):
                fields.add("ends_at")
            kwargs["update_fields"] = fields
        changed = not previous or any(
            getattr(self, key) != getattr(previous, key)
            for key in ("status", "starts_at", "customer_id", "treatment_id")
            if not fields or key in fields or key.removesuffix("_id") in fields
        )
        status = previous.status if previous and fields and "status" not in fields else self.status
        if status == self.Status.CANCELLED:
            changed = previous is not None and previous.status != status
        if changed:
            start = previous.starts_at if previous and fields and "starts_at" not in fields else self.starts_at
            if start and timezone.is_aware(start) and start <= timezone.now():
                self.mail_status, self.mail_event = self.MailStatus.NONE, None
            else:
                self.mail_status, self.mail_event = self.MailStatus.PENDING, uuid4()
        super().save(*args, **kwargs)
        if changed and self.mail_event:
            transaction.on_commit(
                lambda pk=self.pk, event=self.mail_event: deliver(pk, event), robust=True
            )

    BREAK = timedelta(minutes=30)

    @classmethod
    def blocking(cls):
        return cls.objects.exclude(status=cls.Status.CANCELLED)

    def clean(self):
        if not self.starts_at or not self.treatment_id:
            return
        if timezone.is_naive(self.starts_at):
            raise ValidationError("Der Termin benötigt eine Zeitzone.")
        previous = Appointment.objects.filter(pk=self.pk).first() if self.pk else None
        changed = not previous or previous.treatment_id != self.treatment_id
        if changed:
            treatment = Treatment.objects.filter(pk=self.treatment_id).first()
            if not treatment:
                return
            if not treatment.active:
                raise ValidationError("Diese Behandlung ist nicht buchbar.")
            duration = timedelta(minutes=treatment.duration_minutes)
        else:
            duration = previous.ends_at - previous.starts_at
        self.ends_at = self.starts_at + duration
        if self.status == self.Status.CANCELLED:
            return
        start = timezone.localtime(self.starts_at, ZURICH)
        end = timezone.localtime(self.ends_at, ZURICH)
        if start.minute % 15 or start.second or start.microsecond:
            raise ValidationError("Termine beginnen zu jeder Viertelstunde.")
        rescheduled = changed or previous.starts_at != self.starts_at or previous.status == self.Status.CANCELLED
        if rescheduled and start <= timezone.now():
            raise ValidationError("Der Termin muss in der Zukunft liegen.")
        if start.date() != end.date() or not OpeningHours.objects.filter(
            weekday=start.weekday(), opens_at__lte=start.time(), closes_at__gte=end.time()
        ).exists():
            raise ValidationError("Der Termin liegt ausserhalb der Öffnungszeiten.")
        # Allow confirmation of existing reservations made before the gap was introduced.
        gap = self.BREAK if rescheduled else timedelta()
        if self.overlaps(Absence.objects.all()) or self.overlaps(self.blocking().exclude(pk=self.pk), gap):
            raise ValidationError("Der Zeitraum ist bereits belegt.", code="occupied")

    def __str__(self):
        return f"{timezone.localtime(self.starts_at, ZURICH):%d.%m.%Y %H:%M} · {self.customer}"
