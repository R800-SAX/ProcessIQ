# ProcessIQ Deployment Guide

## Local Development (Windows PowerShell)
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m flask --app run:app db upgrade
.\.venv\Scripts\python.exe -m flask --app run:app seed-demo
.\.venv\Scripts\python.exe -m flask --app run:app run --host 127.0.0.1 --port 5000
```

## Production Deployment (Docker / Gunicorn)
1. Provision managed **MySQL 8** and **Redis 7**.
2. Set required environment variables:
   - `FLASK_ENV=production`
   - `SECRET_KEY=<32+ byte random secret>`
   - `DATABASE_URL=mysql+pymysql://user:pass@host:3306/processiq`
   - `REDIS_URL`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`, `TASKS_EAGER=false`
   - Optional AI: `AI_ENABLED=true`, `GEMINI_API_KEY=<key>`, `GEMINI_MODEL=gemini-2.0-flash`
3. Run controlled release migration:
   `flask --app wsgi:app db upgrade`
4. Mount persistent storage at `/app/instance` (or configure shared object storage) for uploads, `.joblib` models, and reports.
5. Start web service (`gunicorn --bind 0.0.0.0:$PORT wsgi:app`) and Celery worker (`celery -A celery_worker.celery worker --loglevel=info`).
