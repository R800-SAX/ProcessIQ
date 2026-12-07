# ProcessIQ Backend Audit Report

## Issues Identified & Resolved
1. **Status Column Mapping**: `_guess_mapping` in `app/services/ingestion.py` did not map `"status"` to `"case_status"`, leaving `Case.completed` as `None` for `ecommerce.csv` and the 5 other supplied CSVs. Fixed `_guess_mapping` and `data.html` quick-validate mapping, and re-committed `ecommerce.csv` (1,000 cases, 5,224 events).
2. **Per-Case SLA & Priority Persistence**: `commit_dataset_version` now persists `sla_hours` and `priority` into `Case.attributes_json`, and `engines/analytics/kpis.py` + `engines/prediction/sla_classifier.py` evaluate per-case SLA when project-level `sla_seconds` is unset.
3. **Dataset Isolation**: `app/blueprints/project_modules.py` and `GET /api/v1/projects/<pid>/charts` scope all queries strictly to a single `dataset_version_id` without combining datasets.
4. **Error Handling & Logging**: Structured request-ID logging (`app/utils/logging.py`), JSON error handlers (`400/401/403/404/409/422/500/503`), and security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`).

## Remaining Limitations
- Celery + Redis worker (`celery_worker.py`) runs in synchronous eager mode (`TASKS_EAGER=true`) locally on Windows.
- Live Gemini API calls require `AI_ENABLED=true` and `GEMINI_API_KEY`; deterministic fallback is active otherwise.
- MySQL 8 and Docker builds are configured (`PyMySQL`, `Dockerfile`, `docker-compose.yml`) but were not executed against a live MySQL/Docker daemon in this session.
