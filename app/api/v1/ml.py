from datetime import UTC, datetime

from flask import Blueprint, g, jsonify, request
from pydantic import BaseModel, Field, ValidationError

from app.extensions import db
from app.models.ingestion import DatasetVersion
from app.models.ml import ModelRun
from app.services.authorization import record_audit, require_project_role
from app.services.ml_service import predict_remaining_time, train_model_for_project

ml_api_bp = Blueprint("ml_api", __name__)


class TrainModelPayload(BaseModel):
    dataset_version_id: str
    model_type: str = Field(
        pattern="^(anomaly_detection|remaining_time|sla_classification|next_activity)$"
    )


class PredictPayload(BaseModel):
    case_id: str | None = None
    prefix_events: list[dict] | None = None


def _require_model_role(mid: str, min_role: str = "viewer"):
    m = db.session.get(ModelRun, mid)
    if not m:
        return None, (
            {
                "error": {
                    "code": "NOT_FOUND",
                    "message": "Model run not found.",
                    "details": {},
                },
                "request_id": getattr(g, "request_id", None),
            },
            404,
        )
    _, err = require_project_role(m.project_id, min_role=min_role)
    if err:
        return None, err
    return m, None


@ml_api_bp.post("/projects/<pid>/models/train")
def train_model(pid: str):
    project, err = require_project_role(pid, min_role="analyst")
    if err:
        return jsonify(err[0]), err[1]

    try:
        payload = TrainModelPayload.model_validate(request.get_json(silent=True) or {})
    except ValidationError as exc:
        return (
            jsonify(
                {
                    "error": {
                        "code": "VALIDATION_ERROR",
                        "message": "Invalid model training request.",
                        "details": {"errors": exc.errors()},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            422,
        )

    dv = db.session.get(DatasetVersion, payload.dataset_version_id)
    if not dv or dv.dataset.project_id != project.id:
        return (
            jsonify(
                {
                    "error": {
                        "code": "NOT_FOUND",
                        "message": "Dataset version not found in this project.",
                        "details": {},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            404,
        )

    try:
        run = train_model_for_project(project, dv, payload.model_type)
    except ValueError as exc:
        return (
            jsonify(
                {
                    "error": {
                        "code": "VALIDATION_ERROR",
                        "message": str(exc),
                        "details": {},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            409,
        )

    record_audit(project.workspace_id, "model.train", "model_run", run.id)
    db.session.commit()

    return (
        jsonify(
            {
                "data": {
                    "model_run_id": run.id,
                    "model_type": run.model_type,
                    "algorithm": run.algorithm,
                    "status": run.status,
                    "metrics": run.metrics_json,
                },
                "meta": {},
            }
        ),
        201,
    )


@ml_api_bp.get("/models/<mid>")
def get_model(mid: str):
    run, err = _require_model_role(mid)
    if err:
        return jsonify(err[0]), err[1]

    return (
        jsonify(
            {
                "data": {
                    "id": run.id,
                    "model_type": run.model_type,
                    "algorithm": run.algorithm,
                    "status": run.status,
                    "feature_schema": run.feature_schema_json,
                    "metrics": run.metrics_json,
                    "created_at": run.created_at.isoformat(),
                },
                "meta": {},
            }
        ),
        200,
    )


@ml_api_bp.get("/models/<mid>/anomalies")
def get_anomalies(mid: str):
    run, err = _require_model_role(mid)
    if err:
        return jsonify(err[0]), err[1]

    if run.model_type != "anomaly_detection":
        return (
            jsonify(
                {
                    "error": {
                        "code": "VALIDATION_ERROR",
                        "message": "Model is not an anomaly detection run.",
                        "details": {},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            400,
        )

    return (
        jsonify(
            {
                "data": {
                    "status": run.status,
                    "metrics": run.metrics_json,
                    **run.payload_json,
                },
                "meta": {"model_run_id": run.id},
            }
        ),
        200,
    )


@ml_api_bp.post("/models/<mid>/predict")
def predict(mid: str):
    run, err = _require_model_role(mid, min_role="analyst")
    if err:
        return jsonify(err[0]), err[1]

    try:
        payload = PredictPayload.model_validate(request.get_json(silent=True) or {})
    except ValidationError as exc:
        return (
            jsonify(
                {
                    "error": {
                        "code": "VALIDATION_ERROR",
                        "message": "Invalid prediction payload.",
                        "details": {"errors": exc.errors()},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            422,
        )

    parsed_prefix = None
    if payload.prefix_events:
        parsed_prefix = []
        for idx, ev in enumerate(payload.prefix_events, start=1):
            ts = datetime.fromisoformat(str(ev["event_at"]))
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=UTC)
            parsed_prefix.append(
                {
                    "activity": str(ev["activity"]),
                    "event_at": ts,
                    "source_row": int(ev.get("source_row", idx)),
                }
            )

    try:
        pred = predict_remaining_time(
            run, case_id=payload.case_id, prefix_events=parsed_prefix
        )
    except ValueError as exc:
        return (
            jsonify(
                {
                    "error": {
                        "code": "VALIDATION_ERROR",
                        "message": str(exc),
                        "details": {},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            409,
        )

    return (
        jsonify(
            {
                "data": {
                    "prediction_id": pred.id,
                    "case_id": pred.case_id,
                    "cutoff_at": pred.cutoff_at.isoformat(),
                    **pred.prediction_json,
                },
                "meta": {},
            }
        ),
        200,
    )
