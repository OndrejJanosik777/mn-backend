from datetime import datetime, time, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Absence, Appointment, Customer, OpeningHours, Treatment, ZURICH


class PracticeAdminTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = get_user_model().objects.create_superuser(username="test-admin")
        cls.customer = Customer.objects.create(first_name="Eva", last_name="Beispiel", email="eva@example.org")
        cls.treatment = Treatment.objects.get(name="Klassische Massage", duration_minutes=60)
        today = timezone.localdate()
        cls.day = today + timedelta(days=7 - today.weekday())

    def setUp(self):
        self.client.force_login(self.admin)

    def data(self, **changes):
        return {
            "customer": self.customer.pk,
            "treatment": self.treatment.pk,
            "starts_at_0": self.day.isoformat(),
            "starts_at_1": "12:00",
            "status": "pending",
            **changes,
        }

    def test_admin_pages(self):
        index = self.client.get(reverse("admin:index"))
        self.assertContains(index, "Praxisverwaltung")
        for model in (Appointment, Treatment, Customer, Absence, OpeningHours):
            for action in ("changelist", "add"):
                with self.subTest(model=model, action=action):
                    url = reverse(f"admin:appointments_{model._meta.model_name}_{action}")
                    self.assertContains(index, url)
                    self.assertEqual(self.client.get(url).status_code, 200)

    def test_create_conflict_confirm_cancel_and_rebook(self):
        add = reverse("admin:appointments_appointment_add")
        self.assertEqual(self.client.post(add, self.data()).status_code, 302)
        appointment = Appointment.objects.get()
        self.assertEqual(appointment.ends_at - appointment.starts_at, timedelta(hours=1))
        conflict = self.client.post(add, self.data(starts_at_1="12:15"))
        self.assertContains(conflict, "bereits belegt")
        change = reverse("admin:appointments_appointment_change", args=[appointment.pk])
        for status in ("confirmed", "cancelled"):
            self.assertEqual(self.client.post(change, self.data(status=status)).status_code, 302)
            appointment.refresh_from_db()
            self.assertEqual(appointment.status, status)
        self.assertEqual(self.client.post(add, self.data()).status_code, 302)
        self.assertEqual(Appointment.objects.count(), 2)

    def test_customer_history_and_filter(self):
        Appointment.objects.create(customer=self.customer, treatment=self.treatment,
                                   starts_at=datetime.combine(self.day, time(12), ZURICH))
        url = reverse("admin:appointments_appointment_changelist")
        query = f"?customer__id__exact={self.customer.pk}"
        customers = self.client.get(reverse("admin:appointments_customer_changelist"))
        self.assertContains(customers, url + query)
        self.assertContains(self.client.get(url + query), "Eva Beispiel")
        self.assertContains(self.client.get(url, {"q": "eva@example.org", "zeitraum": "upcoming"}), "Eva Beispiel")
        self.assertNotContains(self.client.get(url, {"zeitraum": "past"}), "Eva Beispiel")

    def test_staff_without_permissions_cannot_read_customers(self):
        user = get_user_model().objects.create_user(username="staff", is_staff=True)
        self.client.force_login(user)
        response = self.client.get(reverse("admin:appointments_customer_changelist"))
        self.assertEqual(response.status_code, 403)
