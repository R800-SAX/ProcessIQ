# ProcessIQ BI Studio API Documentation

Base URL: `/api/v1/bi` (Session auth + CSRF + Project RBAC).

- **Data**: `POST /projects/{pid}/datasets/import`, `GET /projects/{pid}/datasets`, `GET /datasets/{did}/schema`, `GET /datasets/{did}/preview`, `POST /datasets/{did}/refresh`, `DELETE /datasets/{did}`
- **Transformations**: `POST /transformations/preview`, `POST /transformations/apply`, `GET /datasets/{did}/transformations`
- **Data Modelling**: `POST /projects/{pid}/models`, `GET /models/{mid}`, `POST /models/{mid}/relationships`, `DELETE /relationships/{rid}`
- **Measures**: `POST /measures/validate`, `POST /projects/{pid}/measures`, `GET /projects/{pid}/measures`, `DELETE /measures/{mid}`
- **Charts**: `POST /charts/query`, `GET /datasets/{did}/recommendations`, `POST /projects/{pid}/charts`
- **Dashboards**: `POST /projects/{pid}/dashboards`, `GET /projects/{pid}/dashboards`, `GET/PATCH/DELETE /dashboards/{did}`, `POST /dashboards/{did}/publish`, `POST /dashboards/{did}/query`, `POST /dashboards/{did}/export`
- **SQL, Analytics & AI**: `POST /projects/{pid}/sql/execute`, `POST /projects/{pid}/sql/queries`, `POST /projects/{pid}/advanced-analytics`, `POST /ai/generate-chart`, `POST /ai/generate-dashboard`
