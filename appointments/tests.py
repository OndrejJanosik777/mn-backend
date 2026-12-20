from datetime import datetime, time, timedelta

from django.core.exceptions import ValidationError
from django.db.models.deletion import ProtectedError
from django.test import TestCase
from django.utils import timezone

from .models import Absence, Appointment, Customer, OpeningHours, Treatment, ZURICH


class ScheduleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer = Customer.objects.create(first_name="Eva", last_name="Test", email="eva@example.org")
        cls.massage = Treatment.objects.get(name="Klassische Massage", duration_minutes=60)
        today = timezone.localdate()
        monday = today + timedelta(days=7 - today.weekday())
        cls.start = datetime.combine(monday, time(12), ZURICH)

    def book(self, start=None):
        return Appointment.objects.create(
            customer=self.customer, treatment=self.massage, starts_at=start or self.start
        )

    def test_catalog(self):
        self.assertEqual(Treatment.objects.count(), 8)
        self.assertEqual(OpeningHours.objects.count(), 8)
        self.assertEqual(Treatment.objects.filter(name="Klassische Massage").count(), 2)

    def test_pending_confirmed_and_cancelled(self):
        booking = self.book()
        self.assertEqual(booking.status, "pending")
        with self.assertRaises(ValidationError):
            self.book(self.start + timedelta(minutes=45))
        booking.status = "confirmed"
        booking.save()
        with self.assertRaises(ValidationError):
            self.book()
        for minutes in (0, 15):
            with self.assertRaises(ValidationError):
                self.book(booking.ends_at + timedelta(minutes=minutes))
        self.book(booking.ends_at + timedelta(minutes=30))
        booking.status = "cancelled"
        booking.save()
        self.book()

    def test_break_before_existing_booking_and_after_cancellation(self):
        later = self.book(self.start + timedelta(minutes=90))
        with self.assertRaises(ValidationError):
            self.book(self.start + timedelta(minutes=15))
        earlier = self.book()
        self.assertEqual(later.starts_at - earlier.ends_at, timedelta(minutes=30))
        earlier.starts_at += timedelta(minutes=15)
        with self.assertRaises(ValidationError):
            earlier.save()
        later.status = "cancelled"
        later.save()
        earlier.save()

    def test_lunch_weekend_and_time_grid(self):
        tuesday = self.start + timedelta(days=1)
        for start in (tuesday.replace(hour=11), self.start + timedelta(days=5),
                      self.start.replace(minute=5), self.start - timedelta(days=14)):
            with self.subTest(start=start), self.assertRaises(ValidationError):
                self.book(start)
        self.book(tuesday.replace(hour=10, minute=30))

    def test_absence_blocks_both_directions(self):
        self.book()
        with self.assertRaises(ValidationError):
            Absence.objects.create(starts_at=self.start, ends_at=self.start + timedelta(days=1))
        Absence.objects.create(starts_at=self.start + timedelta(hours=1), ends_at=self.start + timedelta(days=2))
        with self.assertRaises(ValidationError):
            self.book(self.start + timedelta(hours=2))

    def test_opening_overlap(self):
        with self.assertRaises(ValidationError):
            OpeningHours.objects.create(weekday=0, opens_at=time(11), closes_at=time(13))

    def test_history_preserved(self):
        booking = self.book()
        self.massage.duration_minutes = 75
        self.massage.active = False
        self.massage.save()
        booking.status = "confirmed"
        booking.save()
        self.assertEqual(booking.ends_at, self.start + timedelta(hours=1))
        with self.assertRaises(ValidationError):
            self.book(booking.ends_at)
        with self.assertRaises(ProtectedError):
            self.customer.delete()
        with self.assertRaises(ProtectedError):
            self.massage.delete()

    def test_reschedule_updates_end(self):
        booking = self.book()
        booking.starts_at += timedelta(hours=2)
        booking.save(update_fields=["starts_at"])
        booking.refresh_from_db()
        self.assertEqual(booking.ends_at, self.start + timedelta(hours=3))
