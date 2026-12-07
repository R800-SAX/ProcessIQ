# ProcessIQ Implementation Plan

Master specification: [README.md](README.md)

## Architecture Decision Log (ADL)
- **ADL-001 (Modular Monolith)**: Flask 3 application factory with Blueprints (`auth`, `workspaces`, `datasets`, `analytics`, `ml`, `simulation`, `ai`, `reports`, `api/v1`) and pure-Python `engines/` modules.
- **ADL-002 (Local Python & Dev Server)**: Local environment runs Python 3.12.4 on Windows (`python -m venv .venv`) with Flask dev server; `Dockerfile` targets Python 3.11-slim with Gunicorn for Linux production.
- **ADL-003 (Database & Migrations)**: SQLAlchemy 2 + PyMySQL + Flask-Migrate (Alembic) targeting MySQL 8 in production/Docker, with SQLite fallback available for isolated unit/integration tests when MySQL is not running.
- **ADL-004 (UI/UX)**: Server-rendered Jinja2 + Bootstrap 5 + custom design tokens (`#F7F8FA` background, `#FFFFFF` surface, `#172033` ink, `#3454D1` primary indigo) + Lucide icons.

## Phases

### Phase 1: Foundation (Current)
- Project directory structure (`app/`, `engines/`, `tests/`, `migrations/`, `docs/`, `instance/`)
- `requirements.txt`, `requirements-dev.txt`, `.env.example`, `.gitignore`
- `app/__init__.py` (application factory), `app/config.py`, `app/extensions.py`, `app/utils/logging.py`
- Health routes (`/health/live`, `/health/ready` under `/api/v1` and root `/health`)
- Base templates (`base.html`, `landing.html`), CSS design tokens (`app/static/css/tokens.css`, `app/static/css/app.css`)
- `docker-compose.yml` (MySQL 8, Redis 7), `Dockerfile`, `run.py`, `wsgi.py`
- Initial Alembic migration setup
- Unit & integration tests for app factory, config, and health endpoints + Ruff linting

### Phase 2: Authentication & Workspaces
- User, Workspace, Membership, Project, AuditLog models & migrations
- Flask-Login, Werkzeug password hashing, Flask-WTF CSRF
- Registration, login, logout, workspace/project CRUD, role-based access control, tenant isolation tests

### Phase 3: Data Ingestion & Contracts
- Dataset, DatasetVersion, Case, Event, ValidationIssue models
- CSV/XLSX upload, mapping wizard, timezone & lifecycle validation, preview, commit, synthetic demo datasets

### Phase 4: Core Analytics & Process Explorer
- AnalysisRun, AnalysisResult, Job models
- DFG, variants, KPI service, filters, Cytoscape.js process explorer, overview dashboard

### Phase 5: Diagnostics
- Bottlenecks, performance, conformance (ReferenceWorkflow), root-cause exploration

### Phase 6: Machine Learning
- Feature pipelines (leakage-free), Anomaly detection, Remaining-time regression, SLA classification, model UI

### Phase 7: What-If Simulation
- SimPy discrete-event simulation, baseline & scenario editor, replications & comparison

### Phase 8: AI Insights & Recommendations
- Deterministic recommendation rules, optional `google-genai` Gemini layer, evidence citations, fallback

### Phase 9: Reporting & Audit
- PDF (ReportLab), CSV/XLSX formula-safe exports, audit trail, retention/deletion

### Phase 10: Hardening & Deployment
- CI (GitHub Actions), security headers, browser smoke tests, deployment guide, verified demo
