from app.extensions import db
from app.models.core import _utcnow, _uuid


class AnalysisRun(db.Model):
    """Immutable analysis run tied to a dataset version and filter settings."""

    __tablename__ = "analysis_runs"

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    project_id = db.Column(
        db.String(36),
        db.ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    dataset_version_id = db.Column(
        db.String(36),
        db.ForeignKey("dataset_versions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    parameters_json = db.Column(db.JSON, nullable=False, default=dict)
    engine_version = db.Column(db.String(32), nullable=False, default="1.0.0")
    status = db.Column(db.String(32), nullable=False, default="completed")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_utcnow)

    results = db.relationship(
        "AnalysisResult", back_populates="analysis_run", cascade="all, delete-orphan"
    )


class AnalysisResult(db.Model):
    """Cached computed payload for an AnalysisRun (kpis, graph, variants, etc.)."""

    __tablename__ = "analysis_results"

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    analysis_run_id = db.Column(
        db.String(36),
        db.ForeignKey("analysis_runs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    result_type = db.Column(db.String(64), nullable=False)
    payload_json = db.Column(db.JSON, nullable=False, default=dict)

    analysis_run = db.relationship("AnalysisRun", back_populates="results")


class ReferenceWorkflow(db.Model):
    """User-defined reference workflow for conformance checking."""

    __tablename__ = "reference_workflows"

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    project_id = db.Column(
        db.String(36),
        db.ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    version = db.Column(db.Integer, nullable=False, default=1)
    name = db.Column(db.String(120), nullable=False, default="Reference Model")
    allowed_transitions_json = db.Column(db.JSON, nullable=False, default=list)
    start_end_json = db.Column(db.JSON, nullable=False, default=dict)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_utcnow)


class Job(db.Model):
    """Background or eager job status tracker."""

    __tablename__ = "jobs"
    __table_args__ = (db.Index("ix_jobs_project_status", "project_id", "status"),)

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    project_id = db.Column(
        db.String(36),
        db.ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    type = db.Column(db.String(64), nullable=False)
    status = db.Column(db.String(32), nullable=False, default="queued")
    progress = db.Column(db.Integer, nullable=False, default=0)
    result_ref_id = db.Column(db.String(36), nullable=True)
    error_code = db.Column(db.String(64), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_utcnow)
    finished_at = db.Column(db.DateTime(timezone=True), nullable=True)
