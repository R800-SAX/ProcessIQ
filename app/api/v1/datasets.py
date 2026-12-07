from flask import Blueprint, g, jsonify, request, session
from flask_login import current_user
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.models.core import Project
from app.models.ingestion import Dataset, DatasetVersion
from app.services.authorization import record_audit, require_project_role
from app.services.ingestion import (
    DatasetHasDependenciesError,
    commit_dataset_version,
    delete_dataset_and_artifacts,
    get_dataset_dependencies,
    get_preview,
    save_dataframe_dataset,
    save_uploaded_dataset,
    validate_dataset_version,
)
from datasets.demo.generator import DEMO_CATALOG, generate_demo_dataframe

datasets_api_bp = Blueprint("datasets_api", __name__)


def _resolve_version_and_project(did: str, min_role: str = "viewer"):
    """Resolve either a DatasetVersion ID or Dataset ID and enforce project role."""
    version = db.session.get(DatasetVersion, did)
    if not version:
        dataset = db.session.get(Dataset, did)
        if dataset and dataset.versions:
            version = dataset.versions[0]
    if not version:
        return None, None, (
            {
                "error": {
                    "code": "NOT_FOUND",
                    "message": "Dataset or version not found.",
                    "details": {},
                },
                "request_id": getattr(g, "request_id", None),
            },
            404,
        )
    project, err = require_project_role(version.dataset.project_id, min_role=min_role)
    if err:
        return None, None, err
    return version, project, None


class ValidatePayload(BaseModel):
    mapping: dict[str, str | None]
    timezone: str = Field(default="UTC", max_length=64)
    completion_rule: dict = Field(default_factory=dict)


class DemoPayload(BaseModel):
    domain: str = Field(default="ecommerce")
    seed: int = Field(default=42)


@datasets_api_bp.get("/projects/<pid>/datasets")
def list_datasets(pid: str):
    _, err = require_project_role(pid, min_role="viewer")
    if err:
        return jsonify(err[0]), err[1]

    datasets = (
        Dataset.query.filter_by(project_id=pid)
        .order_by(Dataset.created_at.desc())
        .all()
    )
    items = []
    for ds in datasets:
        latest = ds.versions[0] if ds.versions else None
        items.append(
            {
                "id": ds.id,
                "name": ds.name,
                "is_synthetic": ds.is_synthetic,
                "created_at": ds.created_at.isoformat(),
                "latest_version": {
                    "id": latest.id,
                    "version": latest.version,
                    "status": latest.status,
                    "row_count": latest.row_count,
                    "mapping": latest.mapping_json,
                    "completion_rule": latest.completion_rule_json,
                }
                if latest
                else None,
            }
        )
    return jsonify({"data": items, "meta": {"count": len(items)}}), 200


@datasets_api_bp.post("/projects/<pid>/datasets")
def upload_dataset(pid: str):
    project, err = require_project_role(pid, min_role="analyst")
    if err:
        return jsonify(err[0]), err[1]

    if "file" not in request.files:
        return (
            jsonify(
                {
                    "error": {
                        "code": "VALIDATION_ERROR",
                        "message": "No file part in request.",
                        "details": {},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            422,
        )

    file_storage = request.files["file"]
    name = request.form.get("name") or file_storage.filename or "Uploaded Dataset"
    try:
        version = save_uploaded_dataset(
            project_id=project.id,
            user_id=current_user.id,
            name=name,
            file_storage=file_storage,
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
            422,
        )

    record_audit(project.workspace_id, "dataset.upload", "dataset_version", version.id)
    db.session.commit()

    return (
        jsonify(
            {
                "data": {
                    "dataset_id": version.dataset_id,
                    "dataset_version_id": version.id,
                    "status": version.status,
                    "row_count": version.row_count,
                    "mapping": version.mapping_json,
                },
                "meta": {},
            }
        ),
        201,
    )


@datasets_api_bp.get("/datasets/<did>/preview")
def preview_dataset(did: str):
    version, _, err = _resolve_version_and_project(did, min_role="viewer")
    if err:
        return jsonify(err[0]), err[1]

    page = request.args.get("page", default=1, type=int)
    per_page = min(request.args.get("per_page", default=50, type=int), 100)
    data = get_preview(version, page=page, per_page=per_page)
    return jsonify({"data": data, "meta": {"dataset_version_id": version.id}}), 200


@datasets_api_bp.post("/datasets/<did>/validate")
def validate_dataset(did: str):
    version, project, err = _resolve_version_and_project(did, min_role="analyst")
    if err:
        return jsonify(err[0]), err[1]

    try:
        payload = ValidatePayload.model_validate(request.get_json(silent=True) or {})
    except ValidationError as exc:
        return (
            jsonify(
                {
                    "error": {
                        "code": "VALIDATION_ERROR",
                        "message": "Invalid validation payload.",
                        "details": {"errors": exc.errors()},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            422,
        )

    result = validate_dataset_version(
        version,
        mapping=payload.mapping,
        timezone_name=payload.timezone or project.timezone,
        completion_rule=payload.completion_rule,
    )
    return jsonify({"data": result, "meta": {"dataset_version_id": version.id}}), 200


@datasets_api_bp.post("/datasets/<did>/commit")
def commit_dataset(did: str):
    version, project, err = _resolve_version_and_project(did, min_role="analyst")
    if err:
        return jsonify(err[0]), err[1]

    try:
        result = commit_dataset_version(version, timezone_name=project.timezone)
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

    record_audit(project.workspace_id, "dataset.commit", "dataset_version", version.id)
    db.session.commit()
    return jsonify({"data": result, "meta": {}}), 200


@datasets_api_bp.get("/datasets/<did>/dependencies")
def dataset_dependencies(did: str):
    dataset = db.session.get(Dataset, did)
    if not dataset:
        return (
            jsonify(
                {
                    "error": {"code": "NOT_FOUND", "message": "Dataset not found.", "details": {}},
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            404,
        )
    _, err = require_project_role(dataset.project_id, min_role="viewer")
    if err:
        return jsonify(err[0]), err[1]

    latest = dataset.versions[0] if dataset.versions else None
    deps = get_dataset_dependencies(dataset)
    return (
        jsonify(
            {
                "data": {
                    "dataset_id": dataset.id,
                    "name": dataset.name,
                    "is_synthetic": dataset.is_synthetic,
                    "status": latest.status if latest else "unknown",
                    "row_count": latest.row_count if latest else 0,
                    "dependencies": deps,
                },
                "meta": {},
            }
        ),
        200,
    )


@datasets_api_bp.delete("/datasets/<did>")
def delete_dataset(did: str):
    dataset = db.session.get(Dataset, did)
    if not dataset:
        return (
            jsonify(
                {
                    "error": {
                        "code": "NOT_FOUND",
                        "message": "Dataset not found.",
                        "details": {},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            404,
        )
    project, err = require_project_role(dataset.project_id, min_role="admin")
    if err:
        return jsonify(err[0]), err[1]

    confirm_q = request.args.get("confirm", "").lower() == "true"
    body = request.get_json(silent=True) or {}
    confirm_body = bool(body.get("confirm")) if isinstance(body, dict) else False
    confirm = confirm_q or confirm_body

    try:
        result = delete_dataset_and_artifacts(dataset, confirm=confirm)
        if session.get(f"selected_dv_{project.id}") in result["dv_ids"]:
            session.pop(f"selected_dv_{project.id}", None)
        record_audit(project.workspace_id, "dataset.delete", "dataset", did)
        db.session.commit()
    except DatasetHasDependenciesError as exc:
        db.session.rollback()
        return (
            jsonify(
                {
                    "error": {
                        "code": "HAS_DEPENDENCIES",
                        "message": "Dataset has dependent records requiring confirmation.",
                        "details": {"dependencies": exc.dependencies},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            409,
        )
    except SQLAlchemyError:
        db.session.rollback()
        return (
            jsonify(
                {
                    "error": {
                        "code": "INTERNAL_ERROR",
                        "message": "Database error while deleting dataset.",
                        "details": {},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            500,
        )

    return jsonify({"data": result, "meta": {}}), 200


@datasets_api_bp.post("/projects/<pid>/demo")
def load_demo_dataset(pid: str):
    project: Project | None
    project, err = require_project_role(pid, min_role="analyst")
    if err:
        return jsonify(err[0]), err[1]

    try:
        payload = DemoPayload.model_validate(request.get_json(silent=True) or {})
    except ValidationError as exc:
        return (
            jsonify(
                {
                    "error": {
                        "code": "VALIDATION_ERROR",
                        "message": "Invalid demo payload.",
                        "details": {"errors": exc.errors()},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            422,
        )

    if payload.domain not in DEMO_CATALOG:
        return (
            jsonify(
                {
                    "error": {
                        "code": "VALIDATION_ERROR",
                        "message": "Unknown demo domain.",
                        "details": {"supported": list(DEMO_CATALOG.keys())},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            422,
        )

    meta = DEMO_CATALOG[payload.domain]
    df = generate_demo_dataframe(payload.domain, seed=payload.seed)
    completion_rule = {"terminal_activities": meta["terminal_activities"]}
    version = save_dataframe_dataset(
        project_id=project.id,
        user_id=current_user.id,
        name=meta["name"],
        df=df,
        completion_rule=completion_rule,
        is_synthetic=True,
    )
    validate_dataset_version(
        version,
        mapping=version.mapping_json,
        timezone_name="UTC",
        completion_rule=completion_rule,
    )
    commit_res = commit_dataset_version(version, timezone_name="UTC")

    if not project.sla_seconds:
        project.sla_seconds = meta["sla_seconds"]
    record_audit(project.workspace_id, "dataset.load_demo", "dataset_version", version.id)
    db.session.commit()

    return (
        jsonify(
            {
                "data": {
                    "dataset_id": version.dataset_id,
                    "dataset_version_id": version.id,
                    "is_synthetic": True,
                    "description": meta["description"],
                    **commit_res,
                },
                "meta": {},
            }
        ),
        201,
    )
