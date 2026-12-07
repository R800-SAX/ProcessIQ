# ProcessIQ BI Studio Architecture

- **Models** (`app/models/bi.py`): `BIDataset`, `BITransformationPipeline`, `BISemanticModel`, `BIRelationship`, `BIMeasure`, `BIChart`, `BIDashboard`, `BIDashboardPage`, `BIWidget`, `BIDashboardVersion`, `BISavedQuery`.
- **Engines** (`engines/bi/`):
  - `connectors.py`: File parsing, SSRF-safe REST API connector, read-only DB connector, Parquet persistence.
  - `transforms.py`: Deterministic DataFrame pipeline preserving original uploaded files.
  - `semantic_model.py`: NetworkX cycle detection + cardinality-safe joins preventing double counting.
  - `iq_expressions.py`: Lark LALR grammar & AST evaluator.
  - `sql_studio.py`: In-memory DuckDB sandbox (`SET enable_external_access=false`).
  - `chart_query.py`: Server-side aggregation & Plotly/Leaflet trace builder.
  - `advanced_analytics.py`: Descriptive stats, correlation, Pareto/ABC, KMeans segmentation, SimpleExpSmoothing forecast.
- **Services & APIs**: `app/services/bi_ai.py`, `app/services/bi_export.py`, `app/api/v1/bi.py`, `app/blueprints/bi.py`.
