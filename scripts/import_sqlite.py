"""One-time migration from local SQLite into an empty PostgreSQL database."""
import io
import os
import sys
from pathlib import Path
from unittest.mock import patch

import django

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
os.environ["MN_DB_ENGINE"] = "postgresql"
from django.conf import settings
from django.core.management import call_command
from django.db import connections, transaction


def snapshot(alias):
    stream = io.StringIO()
    call_command("dumpdata", "auth.group", "auth.user", "appointments", "admin.logentry",
                 database=alias, use_natural_foreign_keys=True, stdout=stream, verbosity=0)
    return stream.getvalue()


if __name__ == "__main__":
    settings.DATABASES["source"] = {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": (ROOT / "db.sqlite3").as_uri() + "?mode=ro",
    }
    django.setup()
    from appointments.models import OpeningHours, Treatment, Appointment, Customer
    from django.contrib.auth import get_user_model

    target = connections["default"]
    if target.vendor != "postgresql" or target.introspection.table_names():
        raise RuntimeError("Only an empty PostgreSQL database can be initialized.")
    source_data = snapshot("source")
    with transaction.atomic():
        call_command("migrate", interactive=False, verbosity=0)
        # Only the empty target's automatically seeded catalog is replaced.
        OpeningHours.objects.all().delete()
        Treatment.objects.all().delete()
        with patch("sys.stdin", io.StringIO(source_data)):
            call_command("loaddata", "-", format="json", verbosity=0)
        if snapshot("default") != source_data or snapshot("source") != source_data:
            raise RuntimeError("Data comparison failed. Rolling back.")
        for model in (get_user_model(), Customer, Treatment, OpeningHours, Appointment):
            print(model.__name__, model.objects.count())
    print("Data verified. Session cookies require a fresh login.")
