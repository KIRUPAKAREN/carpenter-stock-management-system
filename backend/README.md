# Carpenter Stock Management

Django-based carpenter shop management system with multi-shop isolation, inventory, vendors, purchases, quotations, sales, invoices, customer portal, PWA assets, and notification integration hooks.

## Local Setup

```powershell
.\venv\Scripts\activate
copy .env.example .env
python manage.py migrate
python manage.py runserver 127.0.0.1:8000
```

Update `.env` with the project database and secret settings before starting.

## Production Server

```powershell
python manage.py collectstatic --noinput
.\venv\Scripts\waitress-serve.exe --host=0.0.0.0 --port=8000 carpenter_stock_management.wsgi:application
```

PWA installation requires HTTPS. Static files are served by WhiteNoise.

## Verification

```powershell
python manage.py check
python manage.py test
python manage.py makemigrations --check --dry-run
python manage.py check --deploy
```

## Database Backup

```powershell
python manage.py backup_database
PowerShell -NoProfile -ExecutionPolicy Bypass -File .\scripts\create_backup_task.ps1
```

The backup task runs at 2:00 AM and retains 30 recent `.dump` files.

## External Integrations

Configure these variables in `.env`:

- SMTP: `EMAIL_BACKEND`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`, `DEFAULT_FROM_EMAIL`
- Twilio: `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER`
- WhatsApp: `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_ACCESS_TOKEN`

Notification attempts are recorded in the database even when provider configuration is missing.
