# Medicina Naturalis Backend

Django mit Django REST Framework und Python 3.14. Die lokale Praxisdatenbank
läuft auf PostgreSQL unter 127.0.0.1:5432. Die bestehende SQLite-Datei
ist der Stand vor dem Umstieg und wird nicht synchronisiert.

## Lokaler Start in PowerShell

PostgreSQL starten und im Projektordner ausführen:

```powershell
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

- [Django Admin](http://127.0.0.1:8000/admin/)
- [API-Status](http://127.0.0.1:8000/api/health/)
- [React-Verwaltung](http://127.0.0.1:3000/verwaltung) bei laufendem Frontend

## Installation auf einem neuen Rechner

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -c "import secrets; open('.env','x').write('DJANGO_SECRET_KEY='+secrets.token_hex(48)+'\nDJANGO_DEBUG=1\n')"
```

Für eine neue lokale PostgreSQL-Installation einmalig scripts/setup_postgres.py
mit dem Python der virtuellen Umgebung starten. Es erstellt mn_user und
mn_database und ergänzt die .env. MN_DB_ENGINE auf postgresql setzen.
Danach migrate und bei einer Neuinstallation createsuperuser ausführen.
Das Skript scripts/import_sqlite.py ist nur für die einmalige Übernahme
in eine leere Datenbank vor migrate vorgesehen. Es überträgt keine Sitzungen.
Bei der Übernahme alle schreibenden Prozesse anhalten.

## Tests und Sicherungen

```powershell
.\.venv\Scripts\python.exe manage.py check --database default
.\.venv\Scripts\python.exe scripts/test_postgres.py
.\.venv\Scripts\python.exe scripts/backup_postgres.py
```

Die Tests laufen in einem temporären PostgreSQL-Schema. Der Datenbankbenutzer
benötigt kein CREATEDB. Das Backup-Skript erzeugt pro Aufruf eine lokale
Datei in backups/ und prüft die Lesbarkeit mit pg_restore. Der Ordner enthält
vertrauliche Daten. Keine automatische Ausführung oder externe Sicherung.
Bei Bedarf PG_BIN auf den Ordner mit pg_dump und pg_restore setzen.

## REST-API für die Terminverwaltung

Die API läuft lokal unter http://127.0.0.1:8000/api/. Beide Schreibweisen mit und ohne abschliessenden Schrägstrich funktionieren bei den Terminrouten. Datum und Uhrzeit gelten in Europe/Zurich.

| Methode | Pfad | Funktion |
| --- | --- | --- |
| GET | /api/treatments/ | Aktive Behandlungen mit ID, Name, Dauer, Beschreibung und Preis in CHF |
| GET | /api/opening-hours/ | Zeitfenster je Wochentag, Montag = 0 |
| GET | /api/appointments/busy?week=2035-01-01 | Belegte Zeiten ab Montag für sieben Tage, einschliesslich Abwesenheiten |
| POST | /api/appointments | Öffentliche Terminanfrage |
| GET | /api/appointments/admin?week=pending | Alle offenen Anfragen |
| GET | /api/appointments/admin?week=2035-01-01 | Wochenansicht mit Kontaktdaten |
| POST | /api/appointments/admin | Interner Termin mit status pending oder confirmed |
| PUT | /api/appointments/admin/{id} | Termin bearbeiten oder bestätigen |
| POST | /api/appointments/admin/{id}/cancel | Termin stornieren |

Für eine Terminanfrage JSON mit Content-Type application/json senden. Die service-ID aus /api/treatments/ übernehmen.

```json
{
  "day": "2035-01-01",
  "time": "13:30",
  "service": 2,
  "name": "Anna Beispiel",
  "email": "anna@example.org"
}
```

Eine neue Anfrage erhält immer den Status pending und blockiert den Termin. Der Server prüft Öffnungszeiten, Ferien, Dauer und Überschneidungen. Belegte Zeiten enthalten nur day, time und finish. 24:00 bezeichnet das Ende eines Tages.

Die Verwaltungsrouten erfordern eine aktive Django-Superuser-Sitzung. Im lokalen Django Admin anmelden und bei Schreibzugriffen das CSRF-Token aus dem Cookie csrftoken im Header X-CSRFToken übergeben. Bei PUT den kompletten Datensatz einschliesslich version aus der letzten Abfrage senden. Beim Stornieren genügt ein JSON-Objekt mit version. Nach einer Änderung neu laden. Der Express-Schlüssel wird nicht verwendet.

Antwortcodes: 201 angelegt, 204 geändert, 400 ungültige Daten, 403 Zugriff verweigert, 404 unbekannte ID, 409 Kollision oder veraltete Version, 429 Anfragelimit erreicht. Lokales Limit für öffentliche Anfragen: zehn Versuche pro Stunde pro Quell-IP. Vor einem Betrieb hinter einem Proxy die Adresszuordnung und das Limit prüfen.

React verwendet die Django-API über den lokalen Express-Proxy. Die Terminbestätigungen werden nach erfolgreichem Speichern über Django versendet. Stammdaten und Abwesenheiten werden im Django Admin gepflegt.


## E-Mail zu Reservationen

RESEND_API_KEY, RESEND_FROM und RESEND_TEST_RECIPIENT gehören in die lokale .env.
Mit onboarding@resend.dev ist nur die Adresse des Resend-Kontos als Empfänger zugelassen.
Für den Kundenversand eine Absenderdomain bei Resend verifizieren, RESEND_FROM auf eine
Adresse dieser Domain setzen und Django neu starten.

Angefragte Termine erhalten eine Eingangsbestätigung, bestätigte Termine eine Zusage.
Eine Änderung von Zeit, Kunde oder Behandlung löst die zum Status passende Nachricht aus.
Beim Wechsel von angefragt oder bestätigt auf storniert wird für zukünftige Termine eine Stornierungsbestätigung verschickt. Alte Daten werden nicht automatisch angeschrieben.
Der Versandstatus ist in beiden Verwaltungsoberflächen sichtbar. Annahme durch Resend ist
kein Zustellnachweis. Fehler verhindern die Speicherung der Buchung nicht.
Für einen erneuten Versuch im Django Admin genau einen künftigen Termin auswählen und die
Versandaktion ausführen. Nach einem Timeout zuvor das Resend-Protokoll prüfen, insbesondere
wenn der erste Versuch mehr als 24 Stunden zurückliegt.
