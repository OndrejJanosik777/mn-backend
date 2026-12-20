from django.urls import re_path

from . import views

urlpatterns = [
    re_path(r"^treatments/?$", views.Treatments.as_view(), name="treatments"),
    re_path(r"^opening-hours/?$", views.Hours.as_view(), name="opening-hours"),
    re_path(r"^appointments/busy/?$", views.Busy.as_view(), name="busy"),
    re_path(r"^appointments/?$", views.RequestAppointment.as_view(), name="request-appointment"),
    re_path(r"^appointments/admin/?$", views.Management.as_view(), name="manage-appointments"),
    re_path(r"^appointments/admin/(?P<pk>[0-9]{1,18})/?$", views.EditAppointment.as_view(), name="edit-appointment"),
    re_path(r"^appointments/admin/(?P<pk>[0-9]{1,18})/cancel/?$", views.CancelAppointment.as_view(), name="cancel-appointment"),
]

urlpatterns.append(re_path(r"^contact/?$", views.Contact.as_view(), name="contact"))
