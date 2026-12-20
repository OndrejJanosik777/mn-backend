from datetime import time

from django.db import migrations


def seed_schedule(apps, schema_editor):
    treatments = apps.get_model("appointments", "Treatment").objects.using(schema_editor.connection.alias)
    hours = apps.get_model("appointments", "OpeningHours").objects.using(schema_editor.connection.alias)
    for name, duration in [
        ("Erstkonsultation", 45),
        ("Klassische Massage", 60),
        ("Klassische Massage", 90),
        ("Klassische Fussreflexzonen-Massage", 60),
        ("Reflektorische Lymphdrainage", 60),
        ("Psychozonen-Massage am Fuss", 60),
        ("Pränatale Metamorphose", 60),
        ("Energiebehandlung", 90),
    ]:
        treatments.get_or_create(name=name, duration_minutes=duration)
    for weekday in (0, 2):
        hours.get_or_create(weekday=weekday, opens_at=time(12), closes_at=time(20, 30))
    for weekday in (1, 3, 4):
        hours.get_or_create(weekday=weekday, opens_at=time(7, 30), closes_at=time(11, 30))
        hours.get_or_create(weekday=weekday, opens_at=time(13, 30), closes_at=time(18))


class Migration(migrations.Migration):
    dependencies = [("appointments", "0001_initial")]
    operations = [migrations.RunPython(seed_schedule, migrations.RunPython.noop)]
