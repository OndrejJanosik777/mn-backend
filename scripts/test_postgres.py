"""Run Django tests in an isolated PostgreSQL schema without granting CREATEDB."""
import os
import sys
from pathlib import Path
from uuid import uuid4

import django
import psycopg
from psycopg import sql

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
os.environ["MN_DB_ENGINE"] = "postgresql"
from django.conf import settings
from django.core.management import call_command
from django.db import connections
from django.test.runner import DiscoverRunner


class SchemaRunner(DiscoverRunner):
    def setup_databases(self, **kwargs):
        with connections["default"].cursor() as cursor:
            cursor.execute("SELECT current_schema()")
            if cursor.fetchone()[0] != schema:
                raise RuntimeError("Test schema not active")
        call_command("migrate", interactive=False, verbosity=0)

    def teardown_databases(self, old_config, **kwargs):
        connections.close_all()


if __name__ == "__main__":
    schema = "test_mn_" + uuid4().hex
    db = settings.DATABASES["default"]
    db["OPTIONS"]["options"] = "-c search_path=" + schema
    django.setup()
    with psycopg.connect(dbname=db["NAME"], user=db["USER"], password=db["PASSWORD"],
                         host=db["HOST"], port=db["PORT"], autocommit=True) as control:
        control.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            failures = SchemaRunner(interactive=False).run_tests([])
        finally:
            connections.close_all()
            control.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
    sys.exit(bool(failures))
