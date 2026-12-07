import os
import re
import uuid
from datetime import UTC

import joblib
import pandas as pd
from flask import current_app

from app.extensions import db
from app.models.core import Project
from app.models.ingestion import Case, DatasetVersion, Event
from app.models.ml import ModelRun, Prediction
from app.services.analysis import load_case_events_for_version
from engines.anomaly_detection.detector import detect_anomalies
from engines.prediction.markov import predict_next_activity, train_markov_next_activity
from engines.prediction.remaining_time import (
    extract_prefix_features,
    train_remaining_time_model,
)
from engines.prediction.sla_classifier import train_sla_classifier


def _models_dir() -> str:
    base = current_app.instance_path
    d = os.path.join(base, "models")
    os.makedirs(d, exist_ok=True)
    return d


def _artifact_path(artifact_key: str) -> str:
    if not re.fullmatch(r"[a-f0-9]{32}\.joblib", artifact_key):
        raise ValueError("Invalid artifact key.")
    return os.path.join(_models_dir(), artifact_key)


def train_model_for_project(
    project: Project,
    dataset_version: DatasetVersion,
    model_type: str,
) -> ModelRun:
    """Train anomaly detection or remaining-time model for a committed dataset version."""
    if dataset_version.status != "committed":
        raise ValueError("Dataset version must be committed before training models.")

    cases_meta, cases_events = load_case_events_for_version(dataset_version.id)

    if model_type == "anomaly_detection":
        res = detect_anomalies(cases_meta, cases_events)
        run = ModelRun(
            project_id=project.id,
            dataset_version_id=dataset_version.id,
            model_type="anomaly_detection",
            algorithm=res.get("algorithm", "IsolationForest"),
            feature_schema_json={
                "features": [
                    "duration_seconds",
                    "event_count",
                    "unique_activities",
                    "repeat_count",
                    "total_cost",
                ]
            },
            metrics_json=res.get("metrics", {"reason": res.get("reason")}),
            payload_json={
                "anomalies": res.get("anomalies", []),
                "score_histogram": res.get("score_histogram", {"labels": [], "counts": []}),
                "basis": res.get("basis", "completed_cases"),
                "caveat": res.get("caveat", ""),
                "reason": res.get("reason", ""),
            },
            status=res["status"],
        )
        db.session.add(run)
        db.session.commit()
        return run

    if model_type == "remaining_time":
        res = train_remaining_time_model(cases_meta, cases_events)
        if res["status"] != "completed":
            run = ModelRun(
                project_id=project.id,
                dataset_version_id=dataset_version.id,
                model_type="remaining_time",
                algorithm="HistGradientBoostingRegressor",
                feature_schema_json={},
                metrics_json={"reason": res.get("reason", "Insufficient data")},
                payload_json={"reason": res.get("reason", "Insufficient data")},
                status="insufficient_data",
            )
            db.session.add(run)
            db.session.commit()
            return run

        key = f"{uuid.uuid4().hex}.joblib"
        joblib.dump(res["pipeline"], _artifact_path(key))
        run = ModelRun(
            project_id=project.id,
            dataset_version_id=dataset_version.id,
            model_type="remaining_time",
            algorithm=res["algorithm"],
            feature_schema_json=res["feature_schema"],
            metrics_json=res["metrics"],
            payload_json={
                "actual_vs_predicted": res.get("actual_vs_predicted", []),
                "basis": res.get("basis", "completed_cases"),
            },
            artifact_key=key,
            status="completed",
        )
        db.session.add(run)
        db.session.commit()
        return run

    if model_type == "sla_classification":
        res = train_sla_classifier(
            cases_meta, cases_events, sla_seconds=project.sla_seconds
        )
        if res["status"] != "completed":
            run = ModelRun(
                project_id=project.id,
                dataset_version_id=dataset_version.id,
                model_type="sla_classification",
                algorithm="RandomForestClassifier",
                feature_schema_json={},
                metrics_json={"reason": res.get("reason", "Insufficient data")},
                payload_json={"reason": res.get("reason", "Insufficient data")},
                status="insufficient_data",
            )
            db.session.add(run)
            db.session.commit()
            return run

        key = f"{uuid.uuid4().hex}.joblib"
        joblib.dump(res["pipeline"], _artifact_path(key))
        run = ModelRun(
            project_id=project.id,
            dataset_version_id=dataset_version.id,
            model_type="sla_classification",
            algorithm=res["algorithm"],
            feature_schema_json=res["feature_schema"],
            metrics_json=res["metrics"],
            payload_json={},
            artifact_key=key,
            status="completed",
        )
        db.session.add(run)
        db.session.commit()
        return run

    if model_type == "next_activity":
        res = train_markov_next_activity(cases_meta, cases_events)
        if res["status"] != "completed":
            run = ModelRun(
                project_id=project.id,
                dataset_version_id=dataset_version.id,
                model_type="next_activity",
                algorithm="MarkovChain",
                feature_schema_json={},
                metrics_json={"reason": res.get("reason", "Insufficient data")},
                payload_json={"reason": res.get("reason", "Insufficient data")},
                status="insufficient_data",
            )
            db.session.add(run)
            db.session.commit()
            return run

        key = f"{uuid.uuid4().hex}.joblib"
        joblib.dump(res["artifact"], _artifact_path(key))
        run = ModelRun(
            project_id=project.id,
            dataset_version_id=dataset_version.id,
            model_type="next_activity",
            algorithm=res["algorithm"],
            feature_schema_json={"input": "current_activity"},
            metrics_json=res["metrics"],
            payload_json={},
            artifact_key=key,
            status="completed",
        )
        db.session.add(run)
        db.session.commit()
        return run

    raise ValueError(f"Unsupported model_type: {model_type}")


def predict_remaining_time(
    model_run: ModelRun,
    case_id: str | None = None,
    prefix_events: list[dict] | None = None,
) -> Prediction:
    """Predict remaining completion time from a stored case or validated prefix events."""
    if model_run.status != "completed" or not model_run.artifact_key:
        raise ValueError("Model is not ready for predictions.")

    pipeline = joblib.load(_artifact_path(model_run.artifact_key))

    if case_id:
        case_obj = Case.query.filter_by(
            id=case_id, dataset_version_id=model_run.dataset_version_id
        ).first()
        if not case_obj:
            raise ValueError("Case not found in model dataset version.")
        evs = (
            Event.query.filter_by(case_id=case_obj.id)
            .order_by(Event.event_at.asc(), Event.source_row.asc())
            .all()
        )
        ev_dicts = [
            {
                "activity": e.activity,
                "event_at": e.event_at,
                "source_row": e.source_row,
            }
            for e in evs
        ]
        target_case_id = case_obj.external_case_id
    elif prefix_events:
        ev_dicts = prefix_events
        target_case_id = "custom_prefix"
    else:
        raise ValueError("Provide either case_id or prefix_events.")

    feat = extract_prefix_features(ev_dicts)
    cutoff_at = ev_dicts[-1]["event_at"]
    if cutoff_at.tzinfo is None:
        cutoff_at = cutoff_at.replace(tzinfo=UTC)

    if model_run.model_type == "next_activity":
        preds = predict_next_activity(pipeline, feat["current_activity"])
        pred_payload = {
            "current_activity": feat["current_activity"],
            "next_activities": preds,
        }
    elif model_run.model_type == "sla_classification":
        X = pd.DataFrame([feat])
        breach_prob = float(pipeline.predict_proba(X)[0][1])
        pred_payload = {
            "sla_breach_probability": round(breach_prob, 4),
            "predicted_breach": bool(breach_prob >= 0.5),
            "current_activity": feat["current_activity"],
            "elapsed_seconds": round(feat["elapsed_seconds"], 2),
        }
    else:
        X = pd.DataFrame([feat])
        pred_sec = max(float(pipeline.predict(X)[0]), 0.0)
        p10_res = float(model_run.metrics_json.get("residual_p10_seconds", 0.0))
        p90_res = float(model_run.metrics_json.get("residual_p90_seconds", 0.0))

        pred_payload = {
            "predicted_remaining_seconds": round(pred_sec, 2),
            "uncertainty_low_seconds": round(max(pred_sec + p10_res, 0.0), 2),
            "uncertainty_high_seconds": round(max(pred_sec + p90_res, 0.0), 2),
            "current_activity": feat["current_activity"],
            "elapsed_seconds": round(feat["elapsed_seconds"], 2),
            "note": "Empirical uncertainty range derived from held-out test residuals.",
        }
    pred_record = Prediction(
        model_run_id=model_run.id,
        case_id=target_case_id,
        cutoff_at=cutoff_at,
        prediction_json=pred_payload,
    )
    db.session.add(pred_record)
    db.session.commit()
    return pred_record
