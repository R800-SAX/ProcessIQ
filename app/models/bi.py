from app.extensions import db
from app.models.core import _utcnow, _uuid


class BIDataset(db.Model):
    """Self-service BI dataset (general tabular data; no event-log columns required)."""

    __tablename__ = "bi_datasets"

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    project_id = db.Column(
        db.String(36),
        db.ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name = db.Column(db.String(160), nullable=False)
    source_type = db.Column(
        db.String(32), nullable=False, default="csv"
    )  # csv, xlsx, json, parquet, sqlite, mysql, postgresql, rest_api, process_log
    source_config_json = db.Column(db.JSON, nullable=False, default=dict)
    storage_key = db.Column(db.String(255), nullable=True)
    schema_json = db.Column(db.JSON, nullable=False, default=list)
    row_count = db.Column(db.Integer, nullable=False, default=0)
    column_count = db.Column(db.Integer, nullable=False, default=0)
    status = db.Column(db.String(32), nullable=False, default="ready")
    created_by = db.Column(
        db.String(36), db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    pipelines = db.relationship(
        "BITransformationPipeline",
        back_populates="dataset",
        cascade="all, delete-orphan",
    )
    measures = db.relationship(
        "BIMeasure", back_populates="dataset", cascade="all, delete-orphan"
    )


class BITransformationPipeline(db.Model):
    """Saved Power Query-style transformation steps for a BI dataset."""

    __tablename__ = "bi_transformation_pipelines"

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    bi_dataset_id = db.Column(
        db.String(36),
        db.ForeignKey("bi_datasets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    steps_json = db.Column(db.JSON, nullable=False, default=list)
    transformed_storage_key = db.Column(db.String(255), nullable=True)
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    dataset = db.relationship("BIDataset", back_populates="pipelines")


class BISemanticModel(db.Model):
    """Semantic data model containing tables and validated relationships."""

    __tablename__ = "bi_semantic_models"

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    project_id = db.Column(
        db.String(36),
        db.ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name = db.Column(db.String(120), nullable=False, default="Default Semantic Model")
    tables_json = db.Column(db.JSON, nullable=False, default=list)
    layout_json = db.Column(db.JSON, nullable=False, default=dict)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_utcnow)

    relationships = db.relationship(
        "BIRelationship", back_populates="model", cascade="all, delete-orphan"
    )


class BIRelationship(db.Model):
    """Validated relationship between two BI tables (1:1, 1:N, bridge M:N)."""

    __tablename__ = "bi_relationships"

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    model_id = db.Column(
        db.String(36),
        db.ForeignKey("bi_semantic_models.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    from_table_id = db.Column(db.String(36), nullable=False)
    from_column = db.Column(db.String(120), nullable=False)
    to_table_id = db.Column(db.String(36), nullable=False)
    to_column = db.Column(db.String(120), nullable=False)
    cardinality = db.Column(
        db.String(16), nullable=False, default="many_to_one"
    )  # one_to_one, many_to_one, one_to_many
    cross_filter_direction = db.Column(
        db.String(16), nullable=False, default="single"
    )  # single, both
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    validation_json = db.Column(db.JSON, nullable=False, default=dict)

    model = db.relationship("BISemanticModel", back_populates="relationships")


class BIMeasure(db.Model):
    """IQ Expressions calculated measure or calculated column."""

    __tablename__ = "bi_measures"

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    project_id = db.Column(
        db.String(36),
        db.ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    bi_dataset_id = db.Column(
        db.String(36),
        db.ForeignKey("bi_datasets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name = db.Column(db.String(120), nullable=False)
    kind = db.Column(db.String(16), nullable=False, default="measure")  # measure, column
    expression = db.Column(db.Text, nullable=False)
    format_str = db.Column(db.String(32), nullable=False, default="#,##0.00")
    description = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_utcnow)

    dataset = db.relationship("BIDataset", back_populates="measures")


class BIChart(db.Model):
    """Saved standalone BI visualization configuration."""

    __tablename__ = "bi_charts"

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    project_id = db.Column(
        db.String(36),
        db.ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    bi_dataset_id = db.Column(
        db.String(36),
        db.ForeignKey("bi_datasets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title = db.Column(db.String(160), nullable=False)
    chart_type = db.Column(db.String(32), nullable=False)
    config_json = db.Column(db.JSON, nullable=False, default=dict)
    created_by = db.Column(
        db.String(36), db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_utcnow)


class BIDashboard(db.Model):
    """Multi-page BI dashboard with GridStack layouts, filters, and publishing."""

    __tablename__ = "bi_dashboards"

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    project_id = db.Column(
        db.String(36),
        db.ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title = db.Column(db.String(160), nullable=False)
    description = db.Column(db.String(500), nullable=True)
    is_published = db.Column(db.Boolean, nullable=False, default=False)
    share_token = db.Column(db.String(64), nullable=True, unique=True)
    sharing_scope = db.Column(
        db.String(24), nullable=False, default="workspace"
    )  # private, workspace
    filters_json = db.Column(db.JSON, nullable=False, default=list)
    version = db.Column(db.Integer, nullable=False, default=1)
    created_by = db.Column(
        db.String(36), db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    pages = db.relationship(
        "BIDashboardPage",
        back_populates="dashboard",
        cascade="all, delete-orphan",
        order_by="BIDashboardPage.order_index.asc()",
    )
    versions = db.relationship(
        "BIDashboardVersion",
        back_populates="dashboard",
        cascade="all, delete-orphan",
        order_by="BIDashboardVersion.version.desc()",
    )


class BIDashboardPage(db.Model):
    """Individual tab/page within a BI Dashboard."""

    __tablename__ = "bi_dashboard_pages"

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    dashboard_id = db.Column(
        db.String(36),
        db.ForeignKey("bi_dashboards.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title = db.Column(db.String(120), nullable=False, default="Page 1")
    order_index = db.Column(db.Integer, nullable=False, default=0)
    filters_json = db.Column(db.JSON, nullable=False, default=list)

    dashboard = db.relationship("BIDashboard", back_populates="pages")
    widgets = db.relationship(
        "BIWidget", back_populates="page", cascade="all, delete-orphan"
    )


class BIWidget(db.Model):
    """GridStack widget (chart, KPI card, text, slicer, map) on a dashboard page."""

    __tablename__ = "bi_widgets"

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    page_id = db.Column(
        db.String(36),
        db.ForeignKey("bi_dashboard_pages.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    widget_type = db.Column(
        db.String(32), nullable=False, default="chart"
    )  # chart, kpi, text, slicer, map
    title = db.Column(db.String(160), nullable=False, default="Untitled")
    layout_json = db.Column(
        db.JSON, nullable=False, default=lambda: {"x": 0, "y": 0, "w": 6, "h": 4}
    )
    config_json = db.Column(db.JSON, nullable=False, default=dict)

    page = db.relationship("BIDashboardPage", back_populates="widgets")


class BIDashboardVersion(db.Model):
    """Immutable snapshot of a published dashboard version."""

    __tablename__ = "bi_dashboard_versions"

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    dashboard_id = db.Column(
        db.String(36),
        db.ForeignKey("bi_dashboards.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    version = db.Column(db.Integer, nullable=False)
    snapshot_json = db.Column(db.JSON, nullable=False, default=dict)
    published_by = db.Column(
        db.String(36), db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_utcnow)

    dashboard = db.relationship("BIDashboard", back_populates="versions")


class BISavedQuery(db.Model):
    """Saved SQL query in SQL Studio."""

    __tablename__ = "bi_saved_queries"

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    project_id = db.Column(
        db.String(36),
        db.ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name = db.Column(db.String(120), nullable=False)
    sql_text = db.Column(db.Text, nullable=False)
    created_by = db.Column(
        db.String(36), db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_utcnow)
