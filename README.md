# ProcessIQ
## AI-Powered Business Process Intelligence & Optimization Platform

**Master implementation specification for Antigravity**

## 1. Agent instructions
Act as a senior software architect, full-stack Python developer, data engineer, ML engineer, process mining specialist, product designer, security engineer and DevOps engineer. Build a working, industry-independent SaaS-style application, not a static prototype. Inspect the existing directory before changing anything. Maintain IMPLEMENTATION_PLAN.md, PROGRESS.md and an architecture decision log. Implement in phases, run tests after each phase, and record actual results. Never claim a feature works without verification. Never fabricate analytics, model accuracy, testimonials or customer counts. Do not delete existing work or deploy to paid services without approval. Ask before destructive operations. Use environment variables for secrets. Implement meaningful empty, loading, error and success states. No placeholder buttons in completed modules.

## 2. Product vision
ProcessIQ transforms timestamped business event logs into actionable operational intelligence. It discovers actual workflows, identifies delays and rework, compares variants, checks conformance, detects unusual cases, predicts remaining completion time, simulates operational changes and generates evidence-backed recommendations. It supports e-commerce, logistics, manufacturing, admissions, IT support, recruitment and event operations through a common event-log schema. It is decision support, not an autonomous decision-maker.

### User journey
Register → create workspace → create project → upload event log or load demo → map columns → validate → run analysis → explore workflows and KPIs → investigate bottlenecks → train eligible models → simulate scenarios → ask AI assistant → export report.

## 3. Technology stack
| Layer | Technology |
|---|---|
| Runtime | Python 3.11 |
| Frontend | HTML5, CSS3, Bootstrap 5, vanilla JavaScript, Jinja2 |
| Backend | Flask 3, application factory, Blueprints, REST JSON APIs |
| Database | MySQL 8, SQLAlchemy 2, PyMySQL, Flask-Migrate/Alembic |
| Authentication | Flask-Login, Werkzeug password hashing, Flask-WTF CSRF |
| Validation | Pydantic 2, server-side file/schema checks |
| Analytics | Pandas, NumPy, SciPy |
| Process mining | NetworkX, directly-follows graph, PM4Py optional adapter |
| ML | Scikit-learn, Joblib |
| Charts | Plotly.js, Chart.js (use each only where needed) |
| Process maps | Cytoscape.js |
| Simulation | SimPy |
| AI | Google Gemini via google-genai SDK, optional |
| Background jobs | Celery, Redis |
| Rate limiting | Flask-Limiter, Redis in production |
| File support | CSV, XLSX via OpenPyXL |
| Reports | ReportLab, Pandas, OpenPyXL |
| Tests | Pytest, Flask test client, Playwright optional browser tests |
| Quality | Ruff, GitHub Actions |
| Deployment | Docker, Gunicorn, Railway or equivalent managed services |

Use compatible pinned dependencies after resolving and testing them. Do not invent package versions. No React, Next.js, Node backend, FastAPI or unnecessary microservices. Use a modular monolith. Windows local development must work without Gunicorn; use Flask dev server locally and Gunicorn on Linux production. Use Docker for Redis and MySQL locally if convenient. Provide synchronous development mode for small analysis jobs; production uses workers.

## 4. UI/UX design specification
Design an original enterprise analytics interface inspired by the usability of mature BI products, not a clone. Use a restrained neutral palette: off-white #F7F8FA, white #FFFFFF, dark ink #172033, muted #64748B, borders #E2E8F0, primary indigo #3454D1. Use semantic amber/red/green only for meaningful statuses. Use Inter or a system sans-serif fallback. Use 14–16px body text, compact 24–30px page titles, consistent 8px spacing, 6–10px corner radii, subtle borders and minimal shadows. Use tabular numerals for KPIs. Use accessible Lucide icons consistently, not emoji.

Avoid glassmorphism, neon glows, gradient backgrounds, oversized hero text, decorative blobs, generic AI illustrations, excessive rounded cards, repetitive card grids, fake testimonials, fake live activity, and animations without purpose. No unnecessary chatbot on every page. Prefer tables, compact toolbars, clear labels, useful charts, whitespace and editorial hierarchy. Landing page should have concise value proposition, real demo workflow, features, supported use cases and CTA. Use actual application screenshots only after implementation. Do not claim real customers.

Application shell: collapsible left sidebar (240px desktop), top bar with breadcrumbs, project selector and account menu, main content area. Sidebar groups: Overview, Data, Process Explorer, Performance, Bottlenecks, Variants, Conformance, Anomalies, Predictions, Simulation, AI Insights, Reports, Settings. On mobile use an accessible drawer and responsive tables. Keyboard navigation, focus indicators, chart text summaries, WCAG AA contrast, labels and reduced motion support. Charts must have units, legends, tooltips and meaningful empty states. Use skeletons only while loading. Support light theme first; dark mode optional after core completion.

### Pages
- Public: landing, product overview, use cases, login, registration, privacy notice.
- Workspace: project list, create project, members and roles, settings.
- Dataset manager: upload dropzone, preview, mapping wizard, validation issues, dataset versions, sample data.
- Overview: filters, total cases, completed cases, median cycle time, P90 cycle time, throughput, SLA breaches, rework, trend charts and top bottlenecks.
- Process explorer: interactive directed graph, frequency/performance toggle, activity and edge details, zoom, fit, variant filters, graph legend.
- Performance: activity statistics, duration distributions, resource workload, time trends, downloadable tables.
- Bottlenecks: ranked transitions, affected cases, excess time estimate, drill-down, evidence and caveats.
- Variants: ordered sequences, frequency, duration and cumulative coverage.
- Conformance: reference workflow configuration, deviations and compliance summary.
- Anomalies: ranked cases, anomaly score, feature evidence and case timeline.
- Predictions: model status, evaluation metrics, remaining-time prediction and uncertainty.
- Simulation studio: baseline settings, scenario editor, run status, side-by-side results and assumptions.
- AI insights: evidence cards, question interface, citations to internal metric IDs, clear fallback if API unavailable.
- Reports: generate, list and download reports.
- Admin/settings: membership, preferences, retention, audit events; no global data access for ordinary workspace admins.

## 5. Architecture and repository
```text
ProcessIQ/
  app/
    __init__.py
    config.py
    extensions.py
    models/
    blueprints/  # auth, workspaces, datasets, analytics, ml, simulation, ai, reports
    api/v1/
    services/    # authorization, ingestion, storage, orchestration
    schemas/
    templates/   # base, components, auth, workspace, dashboard, modules
    static/css/
    static/js/
    static/vendor/
    tasks/
    utils/
  engines/
    process_mining/
    analytics/
    anomaly_detection/
    prediction/
    simulation/
    recommendations/
  datasets/demo/
  scripts/
  migrations/
  tests/unit/
  tests/integration/
  tests/fixtures/
  docs/
  instance/       # ignored private local files
  run.py
  wsgi.py
  celery_worker.py
  requirements.txt
  requirements-dev.txt
  Dockerfile
  docker-compose.yml
  .env.example
  .gitignore
  README.md
  IMPLEMENTATION_PLAN.md
  PROGRESS.md
```
Browser → Flask views/API → authorization and service layer → engines → MySQL/private storage. Heavy jobs go through Celery/Redis; workers persist status and results. Engines are pure Python where possible and independently testable. Every analysis is tied to an immutable dataset version, filter settings, algorithm version and job ID. Store timestamps in UTC and display configured timezone. Use pagination and server-side aggregation. Never load entire large logs into browser. Use structured logging with request IDs, without raw sensitive data.

## 6. Database design
Use foreign keys, indexed tenant keys, migrations and UTC timestamps. Use UUIDs or consistent opaque identifiers. Every project-scoped query must enforce membership and ownership.
| Table | Important fields |
|---|---|
| users | id, email unique, password_hash, display_name, active, created_at |
| workspaces | id, name, owner_id, created_at |
| memberships | workspace_id, user_id, role, unique pair |
| projects | id, workspace_id, name, industry, timezone, sla_seconds, settings_json |
| datasets | id, project_id, name, created_by |
| dataset_versions | id, dataset_id, version, storage_key, checksum, mapping_json, row_count, status |
| cases | id, dataset_version_id, external_case_id, start_at, end_at, completed, attributes_json |
| events | id, dataset_version_id, case_id, activity, event_at, source_row, resource, lifecycle, attributes_json |
| validation_issues | id, dataset_version_id, row_number, severity, code, message |
| analysis_runs | id, project_id, dataset_version_id, parameters_json, engine_version, status |
| analysis_results | id, analysis_run_id, result_type, payload_json |
| reference_workflows | id, project_id, version, allowed_transitions_json, start_end_json |
| model_runs | id, dataset_version_id, model_type, algorithm, feature_schema_json, metrics_json, artifact_key, status |
| predictions | id, model_run_id, case_id, cutoff_at, prediction_json |
| scenarios | id, project_id, analysis_run_id, name, parameters_json |
| simulation_runs | id, scenario_id, seed, replications, result_json, status |
| jobs | id, project_id, type, status, progress, error_code, created_at, finished_at |
| reports | id, project_id, analysis_run_id, storage_key, format, status |
| ai_sessions | id, project_id, user_id, created_at |
| ai_messages | id, session_id, role, content, evidence_json, created_at |
| audit_logs | id, workspace_id, actor_id, action, target_type, target_id, created_at |

Index events(dataset_version_id, case_id, event_at, source_row), cases(dataset_version_id, external_case_id), projects(workspace_id), jobs(project_id,status). Enforce uniqueness on case external IDs within dataset version. Use transactions for ingestion and publication. Cascade only where safe; define explicit deletion and retention behavior.

## 7. Data ingestion and contracts
Required columns: case_id, activity, timestamp. Optional: resource, department, cost, lifecycle, start_timestamp, end_timestamp, case_status and custom attributes. Support CSV and XLSX. Map arbitrary source names to canonical fields. Require timezone for naive timestamps. Preserve source row order for tied timestamps and warn when ordering is ambiguous. Validate nulls, malformed dates, empty activity names, duplicates, negative costs/durations where invalid, missing case IDs and inconsistent lifecycle pairs. Do not silently delete duplicates; report and allow explicit resolution. Provide validation preview before committing. Use configurable 25 MB / 250,000 row initial limits, safe filenames, private storage, MIME and content checks, XLSX decompression limits, and formula-safe CSV/XLSX exports. No executable uploads.

Completion is defined by explicit case status or configured terminal activities; if neither exists, mark completion unknown and distinguish observed span from completed cycle time. Incomplete cases must not be treated as completed. Provide event-log templates and synthetic demo datasets for e-commerce, IT tickets and university admissions, with fixed random seeds and documented injected bottlenecks. Label all demo data synthetic. Do not send raw logs to external AI services by default.

## 8. Analytics and process mining
### Core algorithms
1. Sort events per case by timestamp and deterministic tie-breaker. Construct directly-follows graph (DFG) with activity nodes and adjacent transition edges. Compute frequency, case coverage, median/P90 inter-event time and start/end distributions. Use NetworkX and serialize graph JSON for Cytoscape. Support frequency thresholds without altering underlying metrics. Optional PM4Py adapter for Inductive Miner and Petri net discovery; label DFG accurately, not a formal executable process model.
2. Variants: ordered activity tuples per case; count, share, cumulative coverage, median duration and rework. Preserve repeated activities.
3. Bottlenecks: rank transitions by affected case count, median/P90 inter-event gap and estimated excess time relative to a configured or comparable baseline. Separate waiting and processing only if start/end lifecycle data supports it. With timestamp-only logs, label gaps inter-event time; do not claim actual queue time or service duration.
4. Rework: repeated activities or configured loops; distinguish expected repeats from suspected rework.
5. Conformance: compare observed transitions and start/end activities with a user-defined reference. Report unexpected transitions and case-level deviations. Optional PM4Py token replay/alignment for suitable formal models; do not equate simple transition checks with full conformance.
6. Root-cause exploration: compare groups by resource, department, variant and time period; use effect sizes, minimum sample sizes and appropriate statistical tests (Mann-Whitney U or Kruskal-Wallis when appropriate). Correct multiple comparisons when testing many groups. Report associations, not causality. Avoid employee ranking without context and authorization.

### KPI definitions
- Total cases = distinct case IDs in selected cohort.
- Completed cases = cases satisfying configured completion rule.
- Completed cycle time = terminal timestamp minus first timestamp.
- Observed span = last observed event minus first event, separately labeled.
- Throughput = completed cases per chosen period.
- SLA breach rate = completed cases above configured SLA / eligible completed cases; report ongoing overdue cases separately.
- Rework rate = cases meeting configured rework rule / eligible cases.
- Activity frequency = event count; resource workload = assigned event/case counts, not utilization unless capacity and service data exist.
- Report median, P90 and sample count; no division by zero. Document filters and cohort semantics. All charts and reports must derive from the same metric service.

## 9. Machine learning models
Do not require a neural network simply for branding. Use interpretable baselines and tabular ML suitable for event logs. Train per dataset/project only when enough eligible data exists. Never invent scores.

| Task | Baseline | Candidate model | Evaluation |
|---|---|---|---|
| Unusual completed cases | IQR/robust z-score | IsolationForest | precision/recall if labeled; otherwise score distribution and manual review |
| Remaining completion time | historical median by current activity | RandomForestRegressor, HistGradientBoostingRegressor | MAE, RMSE, median absolute error, R² when defined |
| SLA breach risk | historical breach rate | LogisticRegression, RandomForestClassifier | PR-AUC, ROC-AUC when defined, precision, recall, F1, calibration |
| Next activity (optional) | transition frequency | RandomForestClassifier or Markov transition model | accuracy, macro F1, top-k accuracy |

### Feature engineering
Case prefixes available at prediction cutoff only: elapsed time, number of events, current activity, previous activity, unique activities, repeat count, recent inter-event gaps, hour/day, known case attributes, and optionally historical workload computed strictly before cutoff. Never use final duration, future events, final status, future resource assignment or case ID as a predictor. Fit encoders/imputers on training data only. Use ColumnTransformer and Pipeline with unknown-category handling. Scale numeric features for logistic regression when appropriate. Exclude sensitive personal attributes by default.

### Training and validation
Split by case and chronological order; no case may appear in both train and test. For strict temporal evaluation, training cases must have completed before validation/test prediction windows. Use grouped temporal validation and a final untouched test set. Tune only on training/validation. Compare against baseline; expose actual performance and do not activate a model that fails agreed criteria. Start with configurable minimum 100 completed cases for regression, 50 cases for exploratory anomaly detection, and adequate positive/negative examples for classification (at least 20 per class as a starting guardrail, not a guarantee). Return insufficient-data state when needed. Record feature schema, training period, split, seed, metrics, dependency versions and dataset checksum. Use random_state=42 where supported. Persist trusted server-generated Joblib artifacts only; never deserialize user-uploaded models. Store residual-based empirical uncertainty ranges with clear limitations. Flag out-of-distribution inputs and stale models. Anomaly scores are not probabilities or proof of fraud. Explain features using transparent comparisons; optional permutation importance on held-out data, not fabricated per-case explanations.

## 10. What-if simulation
Use SimPy discrete-event simulation. Baseline inputs: arrival distribution, routing probabilities, service time distributions, resource capacities, operating schedule if available. Estimate service times only from suitable lifecycle data; otherwise require user-provided assumptions and clearly label synthetic estimates. Support scenarios: add resources, reduce service duration, change routing probabilities, change arrivals, remove an optional step only when explicitly allowed. Validate nonnegative times, valid probabilities, finite horizon and capacity. Handle loops with bounded execution. Run configurable independent replications (default 30) with reproducible seeds and appropriate warm-up. Compare throughput, cycle time, waiting time, utilization and SLA breaches with variability intervals. Use comparable baseline/scenario seeds. Show assumptions and sensitivity; simulation is not a guaranteed forecast. Never infer capacity from resource names alone.

## 11. AI assistant and recommendations
Implement deterministic recommendation rules first: high-delay transitions, repeated steps, SLA hotspots, variant differences and workload imbalance. Each recommendation contains evidence IDs, metric values, sample size, suggested action, limitations and priority rationale. Gemini is an optional natural-language explanation layer using google-genai. Configure GEMINI_MODEL through environment; select a supported model at implementation time. Send only authorized aggregate evidence by default, not raw event logs or identifiers. Require explicit configuration/consent for external processing. Treat uploaded text as untrusted data, never instructions. No arbitrary SQL, code execution or write access for AI. Validate structured output with Pydantic; reject unsupported metric references. AI must distinguish observations from hypotheses, cite internal evidence IDs and say when evidence is insufficient. Use timeouts, rate limits and graceful deterministic fallback. Never expose keys to browser. Core app works without Gemini.

## 12. REST API contract
Base path /api/v1. Session authentication with CSRF on state-changing requests. JSON responses use {data, meta} or {error:{code,message,details}, request_id}. Use 201 for creation, 202 for queued jobs, 400/422 for invalid input, 401 unauthenticated, 403 forbidden, 404 missing, 409 conflicts, 429 rate limits. Paginate list endpoints. Enforce authorization on every object lookup, including jobs and downloads.
| Method | Path | Purpose |
|---|---|---|
| GET | /health/live | Liveness |
| GET | /health/ready | Dependency readiness |
| POST | /auth/register | Register |
| POST | /auth/login | Login |
| POST | /auth/logout | Logout |
| GET | /auth/me | Current user |
| GET/POST | /workspaces | List/create workspace |
| GET/POST | /workspaces/{wid}/members | List/add members (authorized) |
| PATCH/DELETE | /workspaces/{wid}/members/{uid} | Change/revoke membership |
| GET/POST | /workspaces/{wid}/projects | List/create projects |
| GET/PATCH/DELETE | /projects/{pid} | Project details/update/delete |
| GET/POST | /projects/{pid}/datasets | List/upload multipart dataset |
| GET | /datasets/{did}/preview | Paginated preview |
| POST | /datasets/{did}/validate | Validate mapping and completion rules |
| POST | /datasets/{did}/commit | Publish validated version |
| POST | /projects/{pid}/demo | Load synthetic dataset |
| POST | /projects/{pid}/analyses | Start analysis |
| GET | /jobs/{jid} | Job progress/results link |
| GET | /analyses/{aid}/kpis | KPI summary |
| GET | /analyses/{aid}/graph | Process graph |
| GET | /analyses/{aid}/variants | Workflow variants |
| GET | /analyses/{aid}/bottlenecks | Ranked delays |
| GET | /analyses/{aid}/performance | Activity/resource metrics |
| GET | /analyses/{aid}/cases | Case list |
| GET | /analyses/{aid}/cases/{cid} | Case timeline |
| POST | /projects/{pid}/reference-workflows | Save reference |
| GET | /analyses/{aid}/conformance | Conformance results |
| POST | /projects/{pid}/models/train | Train model |
| GET | /models/{mid} | Model metrics/status |
| GET | /models/{mid}/anomalies | Anomaly results |
| POST | /models/{mid}/predict | Predict from validated prefix |
| GET/POST | /projects/{pid}/scenarios | List/create scenarios |
| POST | /scenarios/{sid}/run | Queue simulation |
| GET | /simulations/{rid} | Simulation results |
| GET | /analyses/{aid}/recommendations | Rule-based insights |
| POST | /projects/{pid}/ai/chat | Evidence-grounded assistant |
| GET/POST | /projects/{pid}/reports | List/generate reports |
| GET | /reports/{rid}/download | Authorized file download |

Document request/response schemas, errors, authentication and examples in docs/openapi.yaml. Validate API inputs server-side. Analysis request example: {dataset_version_id, filters:{from,to,activities,resources}, sla_seconds, reference_workflow_id}. Job response: {data:{job_id,status:"queued"}}. Graph response includes nodes [{id,label,count}] and edges [{source,target,count,median_gap_seconds,p90_gap_seconds}]. Use null for undefined metrics. Prediction request includes case_id and cutoff_at or validated prefix. Simulation request includes baseline analysis ID, changed capacities/service assumptions, horizon, seed and replications. Never accept tenant identity from request body as authorization.

## 13. Reporting
Generate PDF executive summary with dataset provenance, filters, KPI table, workflow diagram, bottleneck analysis, model evaluation (if available), simulation comparison, recommendations and limitations. Export case/variant/transition data as CSV and XLSX. Include units and generation timestamp. Use actual results, not placeholder figures. Escape spreadsheet formulas and sanitize filenames. Keep reports private and permission-checked.

## 14. Security and privacy
Roles: owner, admin, analyst, viewer. Owner manages workspace and ownership; admin manages members/projects within workspace; analyst uploads, analyzes, trains and exports; viewer reads authorized results. Enforce on backend, not only UI. Use secure password hashing, unique normalized emails, session rotation on login, CSRF, secure/HttpOnly/SameSite cookies in production, rate limits, HTTPS, parameterized ORM queries, output escaping, CSP and security headers. Restrict CORS to known origins or disable when same-origin. No debug mode in production. Prevent IDOR and path traversal. Validate all upload contents and resource limits. Do not log passwords, API keys or raw sensitive logs. Implement audit trail and explicit dataset deletion with associated artifacts; document backup retention. Use synthetic data for public demos. Do not claim compliance certification. No public registration abuse or unauthenticated access to real data. Add password reset only with a verified email delivery setup; never fake sending.

## 15. Environment configuration
Create .env.example with placeholders only:
```dotenv
FLASK_ENV=development
SECRET_KEY=replace-with-random-secret
DATABASE_URL=mysql+pymysql://processiq:CHANGE_ME@127.0.0.1:3306/processiq
REDIS_URL=redis://127.0.0.1:6379/0
CELERY_BROKER_URL=redis://127.0.0.1:6379/1
CELERY_RESULT_BACKEND=redis://127.0.0.1:6379/2
TASKS_EAGER=true
STORAGE_BACKEND=local
UPLOAD_DIR=instance/uploads
MAX_UPLOAD_MB=25
MAX_EVENT_ROWS=250000
GEMINI_API_KEY=
GEMINI_MODEL=
AI_ENABLED=false
APP_TIMEZONE=UTC
LOG_LEVEL=INFO
```
Use explicit environment-based config rather than relying on deprecated Flask environment behavior. Production must reject default secrets and missing required configuration. Use a least-privilege DB user. Gitignore .env, .venv, private datasets, reports, model artifacts, caches and local DB files.

## 16. Local setup (Windows PowerShell)
Prerequisites: Python 3.11, Git, MySQL 8 or Docker Desktop. Agent must generate actual working configuration and verify these commands against repository:
```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install -r requirements-dev.txt
Copy-Item .env.example .env
# Configure secrets and database URL in .env before migration.
docker compose up -d mysql redis
python -m flask --app run:app db upgrade
python -m flask --app run:app run --debug
```
If MySQL is installed locally, create the database and dedicated user instead of starting duplicate containers. Provide documented seed command, e.g. `python -m flask --app run:app seed-demo`, and implement it before advertising it. Open http://127.0.0.1:5000. For PowerShell activation issues, use .venv\Scripts\python.exe directly rather than weakening system-wide security. Run `python -m pytest` and `ruff check .`. For asynchronous local jobs use a supported Celery environment (Linux container/WSL); eager mode is acceptable for small development datasets.

## 17. Deployment
Create Dockerfile using Python 3.11 slim, non-root user, pinned dependencies, health check and Gunicorn entrypoint `gunicorn --bind 0.0.0.0:$PORT wsgi:app` with correct shell/variable handling. Docker Compose for local web, MySQL, Redis and worker, with persistent volumes and health checks. Railway production architecture: web service, worker service, managed MySQL, Redis and shared durable object storage for uploads/models/reports (implement S3-compatible adapter if deploying separate services). Local filesystem on one service is not shared with another. Run migrations as a controlled release step, not concurrently in every worker. Use environment secrets, TLS, production cookie settings, backups and monitoring. Set job timeouts and retry only idempotent tasks. Provide deployment guide, estimated service requirements and manual verification checklist. Hosting may cost money; do not promise a free tier or create paid resources automatically. Public demo must use synthetic data and resource quotas.

## 18. Testing and acceptance
Unit tests: event ordering, DFG counts, variants, cycle-time calculations, incomplete cases, SLA, missing values, tie timestamps, conformance, feature leakage, simulation reproducibility and export safety. Integration tests: auth, roles, tenant isolation, upload validation, mapping, analysis jobs, model training, predictions, reports and API errors. Use known small fixtures with hand-calculated expected metrics. Test MySQL integration, not SQLite alone. Browser smoke tests: register, create project, load demo, upload, analyze, filter, explore graph, export, mobile navigation. Test disabled AI and API timeout fallback. Test malicious filenames, unauthorized IDs, oversized uploads and formula injection. Add CI for lint, tests and dependency checks. Record actual performance for demo and larger logs; do not claim unmeasured scalability. Target responsive dashboard and background processing for large jobs. Provide screenshots only after successful browser verification.

## 19. Implementation phases
1. Foundation: app factory, configuration, database, migrations, Docker local services, health routes, base templates, design tokens, logging, tests.
2. Authentication/workspaces: registration, login, roles, project CRUD, tenant isolation.
3. Ingestion: upload, mapping, validation, versioning, demo datasets.
4. Core analytics: DFG, variants, KPI service, filters, process explorer and dashboard.
5. Diagnostics: bottlenecks, performance, conformance, root-cause exploration.
6. ML: feature pipelines, anomaly detection, remaining-time regression, SLA classification, evaluation and model UI.
7. Simulation: baseline and scenario editor, SimPy runs, comparison and uncertainty.
8. AI: deterministic recommendations, optional Gemini, evidence and fallback.
9. Reports: PDF/CSV/XLSX, documentation, audit and retention.
10. Hardening/deployment: CI, security checks, browser testing, deployment guide and verified demo.

At each phase: implement, migrate if needed, run tests, inspect UI, fix failures, update PROGRESS.md with files changed, exact commands, results, limitations and next steps. Do not silently skip dependencies or replace real functionality with mocked production data. Optional features must be explicitly labeled. Prioritize the working upload-to-analysis MVP before advanced ML and AI. If blocked, report exact error and proposed resolution. Do not claim deployment until a reachable URL is verified.

## 20. Final deliverables
Working repository, professional responsive application, reproducible local setup, database ER diagram, architecture diagram, API documentation, synthetic datasets and templates, trained model evaluation reports when eligible, test suite, deployment guide, user manual, screenshots and demo walkthrough. Include limitations and future scope for college viva. Add LICENSE only after owner selects license. No fabricated research findings.

## 21. Start now
Read this entire README. Inspect the project directory. Create IMPLEMENTATION_PLAN.md and PROGRESS.md. Begin Phase 1 only. Build the actual foundation, run it, verify the health endpoint and tests, and present the exact local startup instructions and any blockers. Stop at the Phase 1 checkpoint for user review before proceeding. Preserve this README as the master specification; record approved changes separately.
