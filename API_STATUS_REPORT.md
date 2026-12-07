# ProcessIQ API Status Report

All REST API v1 endpoints under `/api/v1` use Pydantic v2 input validation, Flask-Login session authentication, Flask-WTF CSRF protection on state-changing requests, and workspace/project role authorization (`viewer < analyst < admin < owner`).

- **OpenAPI Specification**: `docs/openapi.yaml`
- **Postman Collection**: `docs/ProcessIQ.postman_collection.json`

| Group | Endpoints | Status |
|---|---|---|
| Health | `GET /health/live`, `GET /health/ready` | Verified (200/503) |
| Auth | `POST /auth/register`, `/login`, `/logout`, `GET /auth/me` | Verified (201/200/401/409/422) |
| Workspaces & Projects | `GET/POST /workspaces`, `/workspaces/{wid}/members`, `/workspaces/{wid}/projects`, `GET/PATCH/DELETE /projects/{pid}` | Verified (200/201/403/404/409) |
| Datasets | `GET/POST /projects/{pid}/datasets`, `GET /datasets/{did}/preview`, `POST /datasets/{did}/validate`, `POST /datasets/{did}/commit`, `DELETE /datasets/{did}`, `POST /projects/{pid}/demo` | Verified (200/201/409/422) |
| Analytics & Charts | `GET /projects/{pid}/charts`, `POST /projects/{pid}/analyses`, `GET /jobs/{jid}`, `GET /analyses/{aid}/{kpis,graph,variants,bottlenecks,performance,conformance,root-cause,cases,cases/{cid}}`, `POST /projects/{pid}/reference-workflows` | Verified (200/202/404/409) |
| ML Models | `POST /projects/{pid}/models/train`, `GET /models/{mid}`, `GET /models/{mid}/anomalies`, `POST /models/{mid}/predict` | Verified (200/201/400/409) |
| Simulation, AI & Reports | `GET/POST /projects/{pid}/scenarios`, `POST /scenarios/{sid}/run`, `GET /simulations/{rid}`, `GET /analyses/{aid}/recommendations`, `POST /projects/{pid}/ai/chat`, `GET/POST /projects/{pid}/reports`, `GET /reports/{rid}/download` | Verified (200/201/404/422) |
