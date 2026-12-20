# Medicina Naturalis Backend

Django mit Django REST Framework. Lokale Entwicklung mit Python 3.14 und SQLite.
Die App appointments ist für die spätere Terminverwaltung vorbereitet.

## Lokaler Start in PowerShell

Im Projektordner ausführen. Die virtuelle Umgebung und .env sind auf diesem Rechner bereits angelegt.

```powershell
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py createsuperuser
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

Das Administratorkonto nur einmal anlegen. Danach genügt runserver.

- [Django Admin](http://127.0.0.1:8000/admin/)
- [API-Status](http://127.0.0.1:8000/api/health/)

## Neue Installation

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -c "import secrets; open('.env','x').write('DJANGO_SECRET_KEY='+secrets.token_hex(48)+'\nDJANGO_DEBUG=1\n')"
```

Danach die Schritte unter „Lokaler Start“ durchführen.

## Tests

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py test
```

Der Entwicklungsserver ist nur für lokale Nutzung vorgesehen. Die bestehende Express-Datenbank wird nicht verändert.
# mn-backend
