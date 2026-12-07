from app.extensions import db
from app.models.core import _utcnow, _uuid


class Dataset(db.Model):
    """Logical dataset belonging to a project."""

    __tablename__ = "datasets"

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    project_id = db.Column(
        db.String(36),
        db.ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name = db.Column(db.String(160), nullable=False)
    is_synthetic = db.Column(db.Boolean, nullable=False, default=False)
    created_by = db.Column(
        db.String(36),
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_utcnow)

    project = db.relationship("Project", foreign_keys=[project_id])
    versions = db.relationship(
        "DatasetVersion",
        back_populates="dataset",
        cascade="all, delete-orphan",
        order_by="DatasetVersion.version.desc()",
    )


class DatasetVersion(db.Model):
    """Immutable version of an uploaded or demo event log."""

    __tablename__ = "dataset_versions"

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    dataset_id = db.Column(
        db.String(36),
        db.ForeignKey("datasets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    version = db.Column(db.Integer, nullable=False, default=1)
    storage_key = db.Column(db.String(512), nullable=False)
    original_filename = db.Column(db.String(255), nullable=False)
    checksum = db.Column(db.String(64), nullable=False)
    mapping_json = db.Column(db.JSON, nullable=False, default=dict)
    completion_rule_json = db.Column(db.JSON, nullable=False, default=dict)
    row_count = db.Column(db.Integer, nullable=False, default=0)
    status = db.Column(
        db.String(32), nullable=False, default="uploaded"
    )  # uploaded, validated, committed, failed
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_utcnow)

    dataset = db.relationship("Dataset", back_populates="versions")
    cases = db.relationship(
        "Case", back_populates="dataset_version", cascade="all, delete-orphan"
    )
    validation_issues = db.relationship(
        "ValidationIssue",
        back_populates="dataset_version",
        cascade="all, delete-orphan",
    )


class Case(db.Model):
    """Process case within a committed dataset version."""

    __tablename__ = "cases"
    __table_args__ = (
        db.UniqueConstraint(
            "dataset_version_id", "external_case_id", name="uq_case_dv_ext_id"
        ),
        db.Index("ix_cases_dv_ext", "dataset_version_id", "external_case_id"),
    )

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    dataset_version_id = db.Column(
        db.String(36),
        db.ForeignKey("dataset_versions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    external_case_id = db.Column(db.String(128), nullable=False)
    start_at = db.Column(db.DateTime(timezone=True), nullable=True)
    end_at = db.Column(db.DateTime(timezone=True), nullable=True)
    completed = db.Column(db.Boolean, nullable=True)  # None = unknown
    attributes_json = db.Column(db.JSON, nullable=False, default=dict)

    dataset_version = db.relationship("DatasetVersion", back_populates="cases")
    events = db.relationship(
        "Event", back_populates="case", cascade="all, delete-orphan"
    )


class Event(db.Model):
    """Individual timestamped event belonging to a case."""

    __tablename__ = "events"
    __table_args__ = (
        db.Index(
            "ix_events_dv_case_time_row",
            "dataset_version_id",
            "case_id",
            "event_at",
            "source_row",
        ),
    )

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    dataset_version_id = db.Column(
        db.String(36),
        db.ForeignKey("dataset_versions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    case_id = db.Column(
        db.String(36),
        db.ForeignKey("cases.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    activity = db.Column(db.String(160), nullable=False)
    event_at = db.Column(db.DateTime(timezone=True), nullable=False)
    source_row = db.Column(db.Integer, nullable=False)
    resource = db.Column(db.String(120), nullable=True)
    lifecycle = db.Column(db.String(32), nullable=True)
    cost = db.Column(db.Float, nullable=True)
    attributes_json = db.Column(db.JSON, nullable=False, default=dict)

    case = db.relationship("Case", back_populates="events")


class ValidationIssue(db.Model):
    """Row-level or dataset-level validation finding."""

    __tablename__ = "validation_issues"

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    dataset_version_id = db.Column(
        db.String(36),
        db.ForeignKey("dataset_versions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    row_number = db.Column(db.Integer, nullable=True)
    severity = db.Column(db.String(16), nullable=False)  # error, warning
    code = db.Column(db.String(64), nullable=False)
    message = db.Column(db.String(500), nullable=False)

    dataset_version = db.relationship(
        "DatasetVersion", back_populates="validation_issues"
    )
