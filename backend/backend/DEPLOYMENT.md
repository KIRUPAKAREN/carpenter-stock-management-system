# Deployment Guide

## Prerequisites

- Python 3.13+
- PostgreSQL 14+
- A reverse proxy such as Nginx or IIS
- HTTPS enabled with a valid certificate
- PostgreSQL client tools, including `pg_dump`, for backups

## Environment

Create `.env` from `.env.example`. Set a strong `DJANGO_SECRET_KEY`, production `ALLOWED_HOSTS`, PostgreSQL credentials, and `DJANGO_DEBUG=False`.

```env
DJANGO_DEBUG=False
DJANGO_ALLOWED_HOSTS=your-domain.example
DJANGO_SECRET_KEY=replace-with-a-long-random-secret
DB_NAME=carpenter_shop_db
DB_USER=carpenter_app
DB_PASSWORD=replace-with-a-strong-password
DB_HOST=127.0.0.1
DB_PORT=5432
DJANGO_SECURE_SSL_REDIRECT=True
DJANGO_SECURE_HSTS_SECONDS=31536000
DJANGO_SECURE_PROXY_SSL_HEADER=True
DJANGO_CSRF_TRUSTED_ORIGINS=https://your-domain.example
```

Use an SMTP provider in production:

```env
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=smtp.example.com
EMAIL_PORT=587
EMAIL_HOST_USER=your-smtp-user
EMAIL_HOST_PASSWORD=your-smtp-password
EMAIL_USE_TLS=True
DEFAULT_FROM_EMAIL=noreply@your-domain.example
```

## SMS and WhatsApp

Twilio SMS requires:

- `TWILIO_ACCOUNT_SID`
- `TWILIO_AUTH_TOKEN`
- `TWILIO_FROM_NUMBER`

WhatsApp Cloud API requires:

- `WHATSAPP_PHONE_NUMBER_ID`
- `WHATSAPP_ACCESS_TOKEN`

Do not commit credentials to Git.

## Install and Deploy

```powershell
python -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py check --deploy
```

Serve Django through the installed Windows-compatible Waitress server behind HTTPS:

```powershell
PowerShell -NoProfile -ExecutionPolicy Bypass -File .\scripts\start_waitress.ps1
```

The script runs migrations, collects static files, checks deployment settings, and starts Waitress on port 8000.

Static files are compressed and served by WhiteNoise. Configure the reverse proxy or object storage to serve uploaded `/media/` files from `media/`. Do not expose `backups/`, `.env`, or `venv/` publicly.

PWA installation requires HTTPS. A local secure environment may use `localhost`; remote installations will not work over plain HTTP.

## Database Backups

Create a timestamped PostgreSQL dump:

```powershell
python manage.py backup_database
```

Store backups outside the application directory, encrypt them, and test restoration regularly. On Windows, register the daily 2 AM task:

```powershell
PowerShell -NoProfile -ExecutionPolicy Bypass -File .\scripts\create_backup_task.ps1
```

The task runs `scripts\daily_backup.ps1`, keeps 30 recent dumps, and removes older dumps. The backup command locates `pg_dump.exe` automatically when it is installed under `C:\Program Files\PostgreSQL`.

## Restore Example

```powershell
pg_restore --clean --if-exists --host=localhost --port=5432 --username=postgres --dbname=carpenter_shop_db backup.dump
```
