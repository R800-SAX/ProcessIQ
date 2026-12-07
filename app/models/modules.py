from app.extensions import db
from app.models.core import _utcnow, _uuid


class Scenario(db.Model):
    """What-if simulation scenario parameters."""

    __tablename__ = "scenarios"

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    project_id = db.Column(
        db.String(36),
        db.ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    analysis_run_id = db.Column(
        db.String(36),
        db.ForeignKey("analysis_runs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name = db.Column(db.String(120), nullable=False)
    parameters_json = db.Column(db.JSON, nullable=False, default=dict)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_utcnow)

    runs = db.relationship(
        "SimulationRun", back_populates="scenario", cascade="all, delete-orphan"
    )


class SimulationRun(db.Model):
    """Completed or running SimPy simulation execution."""

    __tablename__ = "simulation_runs"

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    scenario_id = db.Column(
        db.String(36),
        db.ForeignKey("scenarios.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    seed = db.Column(db.Integer, nullable=False, default=42)
    replications = db.Column(db.Integer, nullable=False, default=30)
    result_json = db.Column(db.JSON, nullable=False, default=dict)
    status = db.Column(db.String(32), nullable=False, default="completed")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_utcnow)

    scenario = db.relationship("Scenario", back_populates="runs")


class AISession(db.Model):
    """Conversation session with the evidence-grounded AI assistant."""

    __tablename__ = "ai_sessions"

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    project_id = db.Column(
        db.String(36),
        db.ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id = db.Column(
        db.String(36),
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_utcnow)

    messages = db.relationship(
        "AIMessage", back_populates="session", cascade="all, delete-orphan"
    )


class AIMessage(db.Model):
    """Individual user or assistant message with cited evidence IDs."""

    __tablename__ = "ai_messages"

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    session_id = db.Column(
        db.String(36),
        db.ForeignKey("ai_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    role = db.Column(db.String(16), nullable=False)  # user, assistant
    content = db.Column(db.Text, nullable=False)
    evidence_json = db.Column(db.JSON, nullable=False, default=list)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_utcnow)

    session = db.relationship("AISession", back_populates="messages")


class Report(db.Model):
    """Generated PDF, CSV, or XLSX report artifact."""

    __tablename__ = "reports"

    id = db.Column(db.String(36), primary_key=True, default=_uuid)
    project_id = db.Column(
        db.String(36),
        db.ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    analysis_run_id = db.Column(
        db.String(36),
        db.ForeignKey("analysis_runs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    dataset_version_id = db.Column(
        db.String(36),
        db.ForeignKey("dataset_versions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    created_by = db.Column(
        db.String(36),
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    report_type = db.Column(db.String(64), nullable=False, default="executive_summary")
    title = db.Column(db.String(200), nullable=False, default="Business Process Intelligence Report")
    storage_key = db.Column(db.String(255), nullable=False)
    format = db.Column(db.String(16), nullable=False)  # pdf, csv, xlsx
    status = db.Column(db.String(32), nullable=False, default="completed")
    metadata_json = db.Column(db.JSON, nullable=False, default=dict)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_utcnow)
