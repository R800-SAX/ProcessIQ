# ProcessIQ Test Report

## Automated Test Suite (`pytest -v`)
- **Result**: **35 passed** (0 failed, 0 skipped)
- **Linter (`ruff check .`)**: **All checks passed!**

### Test Coverage Breakdown
- **Unit Tests**:
  - `tests/unit/test_app_factory.py`: App factory testing config, production secret validation.
  - `tests/unit/test_process_mining.py`: DFG & variant ordering, deterministic tie-breaking, incomplete cases & SLA, conformance deviations.
  - `tests/unit/test_ml_leakage.py`: Prefix feature extraction leakage prevention.
  - `tests/unit/test_safety_and_sim.py`: CSV/XLSX formula-injection sanitization, SimPy fixed-seed reproducibility.
- **Integration Tests**:
  - `tests/integration/test_health.py`: Live/ready probes, landing page, JSON 404.
  - `tests/integration/test_auth_workspaces.py`: Registration, login, tenant isolation, role enforcement, last-owner protection, UI flows.
  - `tests/integration/test_ingestion.py`: CSV upload, preview, validation, commit, deletion, synthetic demo loader.
  - `tests/integration/test_analytics_diagnostics.py`: Full demo analysis and diagnostic UI routes.
  - `tests/integration/test_ml_api.py`: Anomaly detection, remaining-time training, prefix prediction.
  - `tests/integration/test_sim_ai_reports.py`: SimPy simulation, deterministic AI fallback, PDF/CSV/XLSX report generation & download.
  - `tests/integration/test_charts_and_ecommerce.py`: `ecommerce.csv` (5,224 events / 1,000 cases), dataset isolation, date filtering, confusion matrix, UI chart pages.
  - `tests/integration/test_all_supplied_datasets.py`: Negative testing on `validation_errors.csv`, all 4 ML models on `ecommerce.csv`, evaluation against `ground_truth.csv`.
  - `tests/integration/test_executive_reports.py`: Corporate A4 PDF & multi-sheet Excel (`Complete BI`) generation, preview, download, history, tenant isolation, and deletion using `ecommerce.csv` (5,224 events / 1,000 cases).
  - `tests/integration/test_workspace_dashboard_ui.py`: Enterprise Workspace Home Dashboard, global sidebar routes, workspace rename/delete, and split-screen auth UI.
  - `tests/integration/test_dataset_deletion.py`: Dataset deletion across failed (`ground_truth.csv`), committed (`ecommerce.csv` with dependencies -> `409` then `?confirm=true` -> `200`), and synthetic datasets, plus file cleanup & `401`/`403`/`404` checks.
  - `tests/unit/test_bi_engines.py`: BI Power Query transformations, semantic relationship anti-double-counting, Lark IQ Expressions safety, DuckDB SQL isolation, SSRF blocking, and chart query aggregations.
  - `tests/integration/test_bi_studio_api.py`: End-to-end BI Studio CSV import, Power Query deduplication, IQ measure, chart query, DuckDB SQL, Pareto analytics, GridStack dashboard publish, and PDF/XLSX export.
