import json
from datetime import datetime, time, timedelta
from unittest.mock import patch

from django.db import transaction
from django.test import TestCase, override_settings
from django.utils import timezone

from .models import Appointment, Customer, Treatment, ZURICH
from .notifications import deliver


@override_settings(RESEND_API_KEY="test", RESEND_FROM="praxis@example.org")
class MailTests(TestCase):
    def setUp(self):
        today = timezone.localdate()
        monday = today + timedelta(days=7 - today.weekday())
        self.booking = Appointment(
            starts_at=datetime.combine(monday, time(12), ZURICH),
            treatment=Treatment.objects.get(name="Erstkonsultation"),
            customer=Customer.objects.create(first_name="Eva", last_name="Test", email="eva@example.org"),
        )
        mock = patch("appointments.notifications.urlopen")
        self.http = mock.start()
        self.addCleanup(mock.stop)
        self.http.return_value.__enter__.return_value.read.return_value = b'{"id":"mail-123"}'

    def save(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.booking.save()
        self.booking.refresh_from_db()

    def payload(self):
        return json.loads(self.http.call_args.args[0].data)

    def test_receipt_confirmation_and_no_duplicates(self):
        self.save()
        data = self.payload()
        self.assertEqual(data["to"], ["eva@example.org"])
        self.assertIn("vorgemerkt", data["text"])
        self.assertIn("12:00–12:45", data["html"])
        self.assertNotIn("Erstkonsultation", str(data))
        self.assertEqual(self.booking.mail_status, "accepted")
        receipt = self.booking.mail_event
        self.save()
        self.assertEqual(self.http.call_count, 1)
        self.booking.status = "confirmed"
        self.save()
        self.assertIn("bestätigt", self.payload()["subject"])
        self.assertNotEqual(receipt, self.booking.mail_event)
        deliver(self.booking.pk, receipt)
        deliver(self.booking.pk, self.booking.mail_event)
        self.assertEqual(self.http.call_count, 2)
        self.booking.starts_at += timedelta(hours=1)
        self.save()
        self.assertIn("13:00", self.payload()["text"])
        self.booking.status = "cancelled"
        self.save()
        self.assertEqual(self.http.call_count, 4)
        self.assertEqual(self.booking.mail_status, "accepted")
        data = self.payload()
        self.assertIn("storniert", data["subject"])
        self.assertIn("13:00", data["text"])
        self.assertIn("findet nicht statt", data["html"])
        self.assertEqual(data["to"], ["eva@example.org"])

    def test_cancel_pending_once(self):
        self.save()
        receipt = self.booking.mail_event
        self.booking.status = "cancelled"
        self.save()
        self.assertNotEqual(receipt, self.booking.mail_event)
        self.assertIn("storniert", self.payload()["subject"])
        self.save()
        self.booking.starts_at += timedelta(hours=1)
        self.save()
        self.assertEqual(self.http.call_count, 2)

    def test_created_cancelled(self):
        self.booking.status = "cancelled"
        self.save()
        self.http.assert_not_called()

    def test_rollback(self):
        with self.captureOnCommitCallbacks(execute=True):
            with transaction.atomic():
                self.booking.save()
                transaction.set_rollback(True)
        self.http.assert_not_called()

    @override_settings(RESEND_FROM="onboarding@resend.dev", RESEND_TEST_RECIPIENT="owner@example.org")
    def test_test_sender(self):
        self.save()
        self.http.assert_not_called()
        self.assertEqual(self.booking.mail_status, "blocked")
        with override_settings(RESEND_TEST_RECIPIENT="eva@example.org"):
            deliver(self.booking.pk, self.booking.mail_event)
        self.http.assert_called_once()

    def test_failed_mail_does_not_lose_booking(self):
        self.http.side_effect = TimeoutError()
        self.save()
        self.assertEqual(self.booking.mail_status, "failed")
        key = self.http.call_args.args[0].get_header("Idempotency-key")
        self.assertTrue(key)
        self.http.side_effect = None
        deliver(self.booking.pk, self.booking.mail_event)
        self.assertEqual(self.http.call_args.args[0].get_header("Idempotency-key"), key)
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.mail_status, "accepted")
