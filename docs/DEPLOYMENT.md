# ProcessIQ Deployment & Operations Guide

## Local Setup (Windows PowerShell)
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m flask --app run:app db upgrade
.\.venv\Scripts\python.exe -m flask --app run:app seed-demo
.\.venv\Scripts\python.exe -m flask --app run:app run --debug
```

## Production Deployment (Docker / Railway)
1. Provision managed **MySQL 8** and **Redis**.
2. Set environment variables:
   - `FLASK_ENV=production`
   - `SECRET_KEY` (strong random 32+ byte secret)
   - `DATABASE_URL` (`mysql+pymysql://...`)
   - `REDIS_URL`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`
   - Optional: `AI_ENABLED=true`, `GEMINI_API_KEY`, `GEMINI_MODEL`
3. Run database migrations as a single controlled release step:
   `flask --app wsgi:app db upgrade`
4. Start web service via Dockerfile (`gunicorn --bind 0.0.0.0:$PORT wsgi:app`).

## Limitations & Scope
- Timestamp-only event logs measure **inter-event time**, not separate queue vs. service time.
- Directly-Follows Graphs (DFGs) represent observed adjacent transitions, not formal Petri nets.
- Simulation service times are synthetic estimates unless lifecycle start/complete pairs are provided.
- ML anomaly scores are exploratory indicators, not probabilities or proof of fraud.
