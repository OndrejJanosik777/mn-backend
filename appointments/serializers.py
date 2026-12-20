from datetime import date, datetime

from django.utils import timezone
from rest_framework import serializers

from .models import Appointment, Customer, OpeningHours, Treatment, ZURICH


class WeekSerializer(serializers.Serializer):
    week = serializers.DateField()

    def validate_week(self, value):
        if value.weekday() or not date(1900, 1, 1) <= value <= date(9998, 12, 31):
            raise serializers.ValidationError("Bitte den Montag der Kalenderwoche angeben.")
        return value


class TreatmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Treatment
        fields = ("id", "name", "duration_minutes", "price_chf", "description")


class HoursSerializer(serializers.ModelSerializer):
    opens_at = serializers.TimeField(format="%H:%M")
    closes_at = serializers.TimeField(format="%H:%M")

    class Meta:
        model = OpeningHours
        fields = ("weekday", "opens_at", "closes_at")


class BookingSerializer(serializers.Serializer):
    day = serializers.DateField()
    time = serializers.TimeField(input_formats=["%H:%M"])
    service = serializers.PrimaryKeyRelatedField(queryset=Treatment.objects.filter(active=True))
    name = serializers.CharField(max_length=160)
    email = serializers.EmailField(max_length=254)

    def validate(self, attrs):
        parts = attrs.pop("name").split(maxsplit=1)
        if len(parts) != 2 or max(map(len, parts)) > 80:
            raise serializers.ValidationError({"name": "Bitte Vor- und Nachnamen angeben."})
        day = attrs.pop("day")
        if not 1900 <= day.year <= 9998:
            raise serializers.ValidationError({"day": "Ungültiges Datum."})
        local = datetime.combine(day, attrs.pop("time"))
        if local.replace(tzinfo=ZURICH, fold=0).utcoffset() != local.replace(tzinfo=ZURICH, fold=1).utcoffset():
            raise serializers.ValidationError({"time": "Zeitumstellung: Bitte andere Uhrzeit wählen."})
        attrs["customer"] = dict(first_name=parts[0], last_name=parts[1], email=attrs.pop("email"))
        attrs["starts_at"] = timezone.make_aware(local, ZURICH)
        attrs["treatment"] = attrs.pop("service")
        return attrs

    @staticmethod
    def resolve_customer(data):
        details = data["customer"]
        existing = Customer.objects.filter(**details).first()
        data["customer"] = existing or Customer.objects.create(**details)

    def create(self, validated_data):
        self.resolve_customer(validated_data)
        return Appointment.objects.create(**validated_data)

    def update(self, instance, validated_data):
        self.resolve_customer(validated_data)
        for field, value in validated_data.items():
            setattr(instance, field, value)
        instance.save()
        return instance


class PublicBookingSerializer(BookingSerializer):
    privacyRead = serializers.BooleanField(write_only=True)
    termsAccepted = serializers.BooleanField(write_only=True)

    def validate(self, attrs):
        if not attrs.pop("privacyRead") or not attrs.pop("termsAccepted"):
            raise serializers.ValidationError("Bitte bestätigen Sie die Datenschutzerklärung und die AGB.")
        return super().validate(attrs)


class ManagedBookingSerializer(BookingSerializer):
    status = serializers.ChoiceField(choices=[Appointment.Status.PENDING, Appointment.Status.CONFIRMED])


class AppointmentSerializer(serializers.ModelSerializer):
    day = serializers.DateTimeField(source="starts_at", format="%Y-%m-%d")
    time = serializers.DateTimeField(source="starts_at", format="%H:%M")
    finish = serializers.DateTimeField(source="ends_at", format="%H:%M")
    service = serializers.IntegerField(source="treatment_id")
    name = serializers.CharField(source="customer")
    email = serializers.EmailField(source="customer.email")
    mail_status = serializers.CharField(source="get_mail_status_display")
    version = serializers.DateTimeField(source="updated_at", format="iso-8601")

    class Meta:
        model = Appointment
        fields = ("id", "day", "time", "finish", "service", "name", "email", "status", "version", "mail_status")
