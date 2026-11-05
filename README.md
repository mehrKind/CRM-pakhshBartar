# CRM-pakhshBartar

Django REST API for the Pakhsh Bartar CRM.

## Local setup (PowerShell)

```powershell
python -m venv env
.\env\Scripts\Activate.ps1
pip install -r requirements.txt
$env:DJANGO_SECRET_KEY = 'replace-with-a-unique-secret-key'
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

`.env.example` documents the required environment variable; `.env` files are not loaded automatically. Set `DJANGO_SECRET_KEY` in your shell or deployment environment. An existing local `.local_secret_key` is supported for local development and is excluded from Git.

The local SQLite database, uploaded media, virtual environment, and secrets are excluded from the repository. Run migrations to create a fresh database.

The current settings are for development (`DEBUG=True` and unrestricted hosts). Configure production settings before deployment.

## Checks

```powershell
python manage.py check
python manage.py test
```

See [SALES_REPORTS.md](SALES_REPORTS.md) for sales reporting documentation.
