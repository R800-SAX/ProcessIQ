# ProcessIQ BI Studio Test Report

- **Full Suite (`pytest -v`)**: **35 passed in 134.52s** (0 failed, 0 skipped)
- **Linter (`ruff check .`)**: **All checks passed!**

### BI Studio Coverage
- `tests/unit/test_bi_engines.py`: Power Query transformations, semantic relationship anti-double-counting, Lark IQ Expressions safety & math, DuckDB SQL isolation (blocking `DROP` and `users` table), SSRF URL blocking (`127.0.0.1`, `192.168.1.10`), and chart query aggregations.
- `tests/integration/test_bi_studio_api.py`: End-to-end Superstore CSV import (no event-log columns), Power Query deduplication, IQ measure creation, chart query, DuckDB SQL execution, Pareto/ABC analytics, GridStack dashboard creation, publishing, corporate PDF & XLSX export, and BI Studio UI routes.
