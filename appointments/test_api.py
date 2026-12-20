from datetime import datetime, time, timedelta

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from .models import Absence, Appointment, Customer, Treatment, ZURICH


class AppointmentApiTests(APITestCase):
    url = "/api/appointments"
    admin = "/api/appointments/admin"

    @classmethod
    def setUpTestData(cls):
        cls.owner = get_user_model().objects.create_superuser(username="owner")
        today = timezone.localdate()
        cls.day = today + timedelta(days=7 - today.weekday())
        cls.week = {"week": cls.day.isoformat()}
        cls.treatment = Treatment.objects.get(name="Klassische Massage", duration_minutes=60)
        cls.payload = dict(name="Anna Test", email="anna@example.org", service=cls.treatment.pk,
                           day=cls.day.isoformat(), time="13:30", privacyRead=True, termsAccepted=True)

    def setUp(self):
        cache.clear()

    def book(self, **values):
        return self.client.post(self.url, {**self.payload, **values}, format="json")

    def test_public_confirmations_required(self):
        for key in ("privacyRead", "termsAccepted"):
            self.assertEqual(self.book(**{key: False}).status_code, 400)
            data = self.payload.copy()
            del data[key]
            self.assertEqual(self.client.post(self.url, data, format="json").status_code, 400)
        self.assertFalse(Appointment.objects.exists())
        self.assertFalse(Customer.objects.exists())

    def test_catalog(self):
        self.treatment.active = False
        self.treatment.save()
        self.assertEqual(len(self.client.get("/api/treatments/").data), 7)
        self.assertEqual(len(self.client.get("/api/opening-hours").data), 8)
        self.assertEqual(self.book().status_code, 400)

    def test_public_booking_conflicts_and_privacy(self):
        response = self.book(status="confirmed", customer=99)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(Appointment.objects.get().status, "pending")
        response = self.client.get(self.url + "/busy", self.week)
        self.assertEqual(response.data["busy"], [
            {"day": self.day.isoformat(), "time": "13:00", "finish": "15:00"}
        ])
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertEqual(self.book(time="14:15", name="Other Person").status_code, 409)
        self.assertEqual(Customer.objects.count(), 1)
        self.assertEqual(self.book(time="14:30").status_code, 409)
        self.assertEqual(self.book(time="14:45").status_code, 409)
        self.assertEqual(self.book(time="15:00").status_code, 201)
        self.assertEqual(Customer.objects.count(), 1)

    def test_invalid_requests(self):
        for invalid in ({"time": "08:30"}, {"time": "15:01"}, {"time": "25:00"},
                        {"day": "2000-01-03"}, {"email": "bad"}, {"name": " "}, {"service": 9999}):
            self.assertEqual(self.book(**invalid).status_code, 400)
        self.assertFalse(Customer.objects.exists())
        self.assertEqual(self.client.get(self.url + "/busy").status_code, 400)

    def test_cross_week_absence(self):
        start = datetime.combine(self.day, time.min, ZURICH)
        Absence.objects.create(starts_at=start - timedelta(days=1),
                               ends_at=start + timedelta(days=1, hours=10), reason="sick")
        busy = self.client.get(self.url + "/busy/", self.week).data["busy"]
        self.assertEqual(busy, [
            dict(day=self.day.isoformat(), time="00:00", finish="24:00"),
            dict(day=(self.day + timedelta(days=1)).isoformat(), time="00:00", finish="10:00"),
        ])
        self.assertEqual(self.book().status_code, 409)

    def test_privileges_and_csrf(self):
        for url in [self.admin, self.admin + "/1", self.admin + "/1/cancel"]:
            self.assertEqual(self.client.post(url, {}, format="json").status_code, 403)
        self.assertEqual(self.client.get(self.admin, self.week).status_code, 403)
        staff = get_user_model().objects.create_user(username="staff", is_staff=True)
        self.client.force_login(staff)
        self.assertEqual(self.client.get(self.admin, self.week).status_code, 403)
        browser = APIClient(enforce_csrf_checks=True)
        browser.force_login(self.owner)
        data = dict(self.payload, status="confirmed")
        self.assertEqual(browser.post(self.admin, data, format="json").status_code, 403)
        browser.get("/admin/")
        token = browser.cookies["csrftoken"].value
        self.assertEqual(browser.post(self.admin, data, format="json", HTTP_X_CSRFTOKEN=token).status_code, 201)

    def test_manage_request(self):
        self.book()
        self.client.force_login(self.owner)
        row = self.client.get(self.admin, {"week": "pending"}).data[0]
        self.assertEqual(row["name"], "Anna Test")
        path = self.admin + "/" + str(row["id"])
        row.update(status="confirmed", time="15:30")
        self.assertEqual(self.client.put(path, row, format="json").status_code, 204)
        self.assertEqual(self.client.put(path, row, format="json").status_code, 409)
        updated = self.client.get(self.admin, self.week).data[0]
        self.assertEqual(updated["finish"], "16:30")
        self.assertEqual(updated["status"], "confirmed")
        self.assertEqual(self.client.post(path + "/cancel", updated, format="json").status_code, 204)
        self.assertEqual(self.book(time="15:30").status_code, 201)
