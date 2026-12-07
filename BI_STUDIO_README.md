# ProcessIQ BI Studio

Self-service Business Intelligence module integrated directly into ProcessIQ.

## Capabilities
- **Get Data**: Upload CSV, XLSX, JSON, Parquet, connect read-only SQLite/MySQL/PostgreSQL or SSRF-safe REST APIs, or import committed ProcessIQ event logs.
- **Transform Data**: Visual Power Query-style step pipeline (`remove_duplicates`, `fill_missing`, `rename_column`, `filter_rows`, `sort_rows`, `change_type`, `date_extract`, `conditional_column`, `group_by`, `pivot`, `unpivot`, `merge_table`, `append_table`).
- **Data Model**: Cytoscape.js relationship editor with `1:1` and `1:N` cardinality validation, duplicate key detection, orphan checks, and cycle prevention.
- **IQ Expressions**: Safe Lark-parsed calculated measures & columns (zero `eval`/`exec`).
- **Dashboard Builder**: GridStack.js multi-page drag-and-drop canvas with Plotly.js charts, Leaflet geographic maps, global slicers, AI assistant, publishing, and corporate PDF/XLSX/CSV exports.
- **SQL Studio**: Isolated in-memory DuckDB query engine (`enable_external_access=false`).
