from app.extensions import db
from app.models.core import _utcnow, _uuid


class ModelRun(db.Model):
    """Trained ML model metadata, evaluation metrics, and artifact reference."""

    __tablename__ = "model_runs"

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
    model_type = db.Column(
        db.String(64), nullable=False
    )  # anomaly_detection, remaining_time
    algorithm = db.Column(db.String(64), nullable=False)
    feature_schema_json = db.Column(db.JSON, nullable=False, default=dict)
    metrics_json = db.Column(db.JSON, nullable=False, default=dict)
    payload_json = db.Column(db.JSON, nullable=False, default=dict)
    artifact_key = db.Column(db.String(255), nullable=True)
    status = db.Column(
        db.String(32), nullable=False, default="completed"
    )  # completed, insufficient_data, failed
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_utcnow)


class Prediction(db.Model):
    """Recorded remaining-time prediction for a case prefix."""

    __tablename__ = "predictions"

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    model_run_id = db.Column(
        db.String(36),
        db.ForeignKey("model_runs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    case_id = db.Column(db.String(128), nullable=False)
    cutoff_at = db.Column(db.DateTime(timezone=True), nullable=False)
    prediction_json = db.Column(db.JSON, nullable=False, default=dict)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_utcnow)
