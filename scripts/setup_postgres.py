"""Provision a fresh local PostgreSQL database without storing admin credentials."""
from getpass import getpass
from pathlib import Path
from secrets import token_urlsafe

import psycopg
from dotenv import dotenv_values
from psycopg import sql


def main():
    env = Path(__file__).resolve().parents[1] / ".env"
    if not env.is_file() or any(k.startswith("MN_DB_") for k in dotenv_values(env)):
        print("Lokale .env fehlt oder hat bereits eine Datenbankkonfiguration.")
        return 1
    print("Medicina Naturalis - PostgreSQL auf 127.0.0.1:5432")
    print("Neue Rolle mn_user und Datenbank mn_database einrichten.")
    for _ in range(3):
        try:
            admin = psycopg.connect(
                host="127.0.0.1", port=5432, dbname="postgres", user="postgres",
                password=getpass("PostgreSQL-Passwort fuer postgres: "),
                connect_timeout=5, autocommit=True,
            )
            break
        except psycopg.OperationalError:
            print("Anmeldung fehlgeschlagen. Bitte Passwort und Server pruefen.")
    else:
        return 1
    with admin:
        if admin.execute("SELECT 1 FROM pg_roles WHERE rolname='mn_user'").fetchone():
            print("mn_user existiert schon. Keine Aenderung.")
            return 1
        if admin.execute("SELECT 1 FROM pg_database WHERE datname='mn_database'").fetchone():
            print("mn_database existiert schon. Keine Aenderung.")
            return 1
        password = token_urlsafe(36)
        with env.open("a", encoding="utf-8") as target:
            admin.execute(sql.SQL("CREATE ROLE mn_user LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD {}").format(sql.Literal(password)))
            target.write("\nMN_DB_ENGINE=sqlite\nMN_DB_NAME=mn_database\nMN_DB_USER=mn_user\n"
                         "MN_DB_HOST=127.0.0.1\nMN_DB_PORT=5432\nMN_DB_PASSWORD=" + password + "\n")
            target.flush()
            admin.execute("CREATE DATABASE mn_database OWNER mn_user ENCODING 'UTF8' TEMPLATE template0")
            admin.execute("REVOKE ALL ON DATABASE mn_database FROM PUBLIC")
    with psycopg.connect(host="127.0.0.1", dbname="mn_database", user="mn_user", password=password) as conn:
        conn.execute("SELECT 1")
    print("Verbindung erfolgreich. Dieses Fenster schliesst automatisch.")
    return 0


if __name__ == "__main__":
    try:
        code = main()
    except psycopg.Error as exc:
        print("PostgreSQL-Fehler", exc.sqlstate, type(exc).__name__)
        code = 1
    if code:
        input("Zum Schliessen Enter druecken.")
    raise SystemExit(code)
