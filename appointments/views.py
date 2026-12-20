from datetime import datetime, time, timedelta

from django.core.exceptions import ValidationError as ModelError
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, permissions, status
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView

from .models import Absence, Appointment, OpeningHours, Treatment, ZURICH
from .serializers import (
    AppointmentSerializer, PublicBookingSerializer, HoursSerializer, ManagedBookingSerializer,
    TreatmentSerializer, WeekSerializer,
)


class Treatments(generics.ListAPIView):
    queryset = Treatment.objects.filter(active=True).order_by("pk")
    serializer_class = TreatmentSerializer


class Hours(generics.ListAPIView):
    queryset = OpeningHours.objects.all()
    serializer_class = HoursSerializer


def week_bounds(request):
    query = WeekSerializer(data=request.query_params)
    query.is_valid(raise_exception=True)
    start = datetime.combine(query.validated_data["week"], time.min, ZURICH)
    return start, start + timedelta(days=7)


class ScheduleView(APIView):
    parser_classes = [JSONParser]

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "no-store"
        return response


class Busy(ScheduleView):
    def get(self, request):
        start, end = week_bounds(request)
        busy = []
        # Exclude candidate treatments too close on either side of an existing booking.
        for queryset, gap in ((Appointment.blocking(), Appointment.BREAK), (Absence.objects.all(), timedelta())):
            periods = queryset.filter(starts_at__lt=end + gap, ends_at__gt=start - gap)
            for begin, finish in periods.values_list("starts_at", "ends_at"):
                begin -= gap
                finish += gap
                cursor = max(timezone.localtime(begin, ZURICH), start)
                until = min(timezone.localtime(finish, ZURICH), end)
                while cursor < until:
                    midnight = datetime.combine(cursor.date() + timedelta(days=1), time.min, ZURICH)
                    busy.append({
                        "day": cursor.date().isoformat(), "time": cursor.strftime("%H:%M"),
                        "finish": "24:00" if until >= midnight else until.strftime("%H:%M"),
                    })
                    cursor = midnight
        busy.sort(key=lambda row: (row["day"], row["time"]))
        return Response({"busy": busy, "now": timezone.localtime().strftime("%Y-%m-%d %H:%M")})


class Conflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "Termin belegt oder zwischenzeitlich geändert."


class BookingThrottle(SimpleRateThrottle):
    scope = "booking"
    rate = "10/hour"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": request.META["REMOTE_ADDR"]}


@transaction.atomic
def save_booking(request, serializer_class, pk=None, cancel=False):
    try:
        booking = None
        if pk is not None:
            booking = get_object_or_404(Appointment.objects.select_for_update(), pk=pk)
            if not isinstance(request.data, dict):
                raise ValidationError("JSON-Objekt erwartet.")
            if booking.status == Appointment.Status.CANCELLED or (
                request.data.get("version") != AppointmentSerializer(booking).data["version"]
            ):
                raise Conflict()
        if cancel:
            booking.status = Appointment.Status.CANCELLED
            booking.save()
        else:
            serializer = serializer_class(booking, data=request.data)
            serializer.is_valid(raise_exception=True)
            serializer.save()
    except ModelError as exc:
        if any(err.code == "occupied" for err in getattr(exc, "error_dict", {}).get("__all__", [])):
            raise Conflict() from exc
        raise ValidationError(exc.messages) from exc
    return Response(status=204 if pk is not None else 201)


class RequestAppointment(ScheduleView):
    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    throttle_classes = [BookingThrottle]

    def post(self, request):
        return save_booking(request, PublicBookingSerializer)


class PracticeAccess(permissions.BasePermission):
    def has_permission(self, request, view):
        return request.user.is_staff and request.user.is_superuser


class PrivateView(ScheduleView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [PracticeAccess]


class Management(PrivateView):
    def get(self, request):
        rows = Appointment.objects.select_related("customer")
        if request.query_params.get("week") == "pending":
            rows = rows.filter(status=Appointment.Status.PENDING)
        else:
            start, end = week_bounds(request)
            rows = rows.filter(starts_at__gte=start, starts_at__lt=end)
        return Response(AppointmentSerializer(rows, many=True).data)

    def post(self, request):
        return save_booking(request, ManagedBookingSerializer)


class EditAppointment(PrivateView):
    def put(self, request, pk):
        return save_booking(request, ManagedBookingSerializer, pk)


class CancelAppointment(PrivateView):
    def post(self, request, pk):
        return save_booking(request, ManagedBookingSerializer, pk, cancel=True)


class ContactThrottle(BookingThrottle):
    scope = "contact"
    rate = "5/hour"

    def parse_rate(self, rate):
        return 5, 900


class Contact(APIView):
    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    parser_classes = [JSONParser]
    throttle_classes = [ContactThrottle]

    def post(self, request):
        from django.conf import settings
        from django.core.validators import validate_email
        from .notifications import send_contact

        if not isinstance(request.data, dict):
            return Response(status=400)
        values = {}
        for key, limit in (("name", 100), ("email", 254), ("message", 1000)):
            value = request.data.get(key)
            if not isinstance(value, str) or not value.strip() or len(value) > limit:
                return Response(status=400)
            values[key] = value.strip()
        try:
            validate_email(values["email"])
        except ModelError:
            return Response(status=400)
        if not settings.RESEND_API_KEY or not settings.RESEND_FROM:
            return Response(status=503)
        try:
            return Response(status=204 if send_contact(**values) else 502)
        except (OSError, ValueError):
            return Response(status=502)

