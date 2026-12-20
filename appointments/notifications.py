import json
from email.utils import parseaddr
from html import escape
from urllib.request import Request, urlopen

from django.conf import settings
from django.utils import timezone

from .models import Appointment, ZURICH


def message(booking):
    start = timezone.localtime(booking.starts_at, ZURICH)
    end = timezone.localtime(booking.ends_at, ZURICH)
    confirmed = booking.status == Appointment.Status.CONFIRMED
    subject = "Ihr Termin ist bestätigt" if confirmed else "Ihre Terminanfrage ist eingegangen"
    intro = (
        "Gerne bestätige ich Ihnen den folgenden Termin in meiner Praxis."
        if confirmed else
        "Vielen Dank für Ihre Anfrage. Der gewünschte Termin ist vorgemerkt. "
        "Er ist erst nach einer separaten Bestätigung durch die Praxis verbindlich."
    )
    contact = "Für Änderungen"
    if booking.status == Appointment.Status.CANCELLED:
        subject = "Ihr Termin wurde storniert"
        intro = "Der folgende Termin wurde storniert und findet nicht statt."
        contact = "Für einen neuen Termin"
    paragraphs = [
        "Guten Tag", intro,
        f"{start:%d.%m.%Y} · {start:%H:%M}–{end:%H:%M} Uhr (Schweizer Zeit)",
        "Medicina Naturalis · Wiedenstrasse 52c · 9470 Buchs SG",
        f"{contact} antworten Sie bitte auf diese E-Mail oder rufen Sie mich unter +41 78 641 63 27 an.",
        "Freundliche Grüsse\nIlona Łypik",
    ]
    body = "".join("<p>" + escape(p).replace("\n", "<br>") + "</p>" for p in paragraphs)
    return {
        "from": settings.RESEND_FROM,
        "to": [booking.customer.email],
        "reply_to": "kontakt@medicina-naturalis.ch",
        "subject": subject + " · Medicina Naturalis",
        "text": "\n\n".join(paragraphs),
        "html": (
            '<div lang="de-CH" style="font:16px/1.6 Arial,sans-serif;color:#234524;max-width:580px;margin:auto">'
            f'<h1 style="font-size:23px">{subject}</h1>{body}</div>'
        ),
    }


def send_to_resend(booking):
    request = Request(
        "https://api.resend.com/emails",
        data=json.dumps(message(booking)).encode(),
        headers={
            "Authorization": "Bearer " + settings.RESEND_API_KEY,
            "Content-Type": "application/json",
            "Idempotency-Key": str(booking.mail_event),
            "User-Agent": "MedicinaNaturalis/1.0",
        },
    )
    with urlopen(request, timeout=6) as response:
        return bool(json.load(response).get("id"))


def deliver(pk, event):
    states = Appointment.MailStatus
    current = Appointment.objects.filter(
        pk=pk, mail_event=event, starts_at__gt=timezone.now(),
        mail_status__in=[states.PENDING, states.BLOCKED, states.FAILED],
    )
    booking = current.select_related("customer").first()
    if not booking:
        return
    sender = parseaddr(settings.RESEND_FROM)[1].lower()
    restricted = sender.endswith("@resend.dev") and (
        booking.customer.email.casefold() != settings.RESEND_TEST_RECIPIENT.casefold()
    )
    if not settings.RESEND_API_KEY or not sender or restricted:
        result = states.BLOCKED
    else:
        try:
            result = states.ACCEPTED if send_to_resend(booking) else states.FAILED
        except (OSError, ValueError):
            result = states.FAILED
    current.update(mail_status=result)


def send_contact(name, email, message):
    sender = settings.RESEND_FROM
    payload = {
        "from": sender,
        "to": ["ondrej.janosik@gmail.com"],
        "reply_to": email,
        "subject": "Kontaktanfrage – Medicina Naturalis",
        "text": f"{name}\n{email}\n\n{message}",
    }
    if not parseaddr(sender)[1].lower().endswith("@resend.dev"):
        payload["cc"] = ["kontakt@medicina-naturalis.ch"]
    request = Request("https://api.resend.com/emails", data=json.dumps(payload).encode(),
                      headers={"Authorization": "Bearer " + settings.RESEND_API_KEY,
                               "Content-Type": "application/json", "User-Agent": "MedicinaNaturalis/1.0"})
    with urlopen(request, timeout=6) as response:
        return bool(json.load(response).get("id"))

