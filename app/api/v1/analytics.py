from flask import Blueprint, g, jsonify, request
from pydantic import BaseModel, Field, ValidationError

from app.extensions import db
from app.models.analytics import AnalysisRun, Job, ReferenceWorkflow
from app.models.ingestion import Case, DatasetVersion, Event
from app.services.analysis import (
    get_analysis_payload,
    load_case_events_for_version,
    run_analysis_sync,
)
from app.services.authorization import record_audit, require_project_role
from engines.analytics.diagnostics import compute_bottlenecks, compute_performance
from engines.analytics.kpis import compute_kpis
from engines.process_mining.dfg import build_dfg_and_variants

analytics_api_bp = Blueprint("analytics_api", __name__)


class AnalysisRequestPayload(BaseModel):
    dataset_version_id: str
    filters: dict = Field(default_factory=dict)
    sla_seconds: int | None = Field(default=None, ge=1)
    reference_workflow_id: str | None = None


class ReferenceWorkflowPayload(BaseModel):
    name: str = Field(default="Reference Workflow", min_length=1, max_length=120)
    allowed_transitions: list[list[str]] = Field(default_factory=list)
    start_activities: list[str] = Field(default_factory=list)
    end_activities: list[str] = Field(default_factory=list)


def _require_analysis_role(aid: str, min_role: str = "viewer"):
    run = db.session.get(AnalysisRun, aid)
    if not run:
        return None, (
            {
                "error": {
                    "code": "NOT_FOUND",
                    "message": "Analysis run not found.",
                    "details": {},
                },
                "request_id": getattr(g, "request_id", None),
            },
            404,
        )
    _, err = require_project_role(run.project_id, min_role=min_role)
    if err:
        return None, err
    return run, None


@analytics_api_bp.post("/projects/<pid>/analyses")
def start_analysis(pid: str):
    project, err = require_project_role(pid, min_role="analyst")
    if err:
        return jsonify(err[0]), err[1]

    try:
        payload = AnalysisRequestPayload.model_validate(
            request.get_json(silent=True) or {}
        )
    except ValidationError as exc:
        return (
            jsonify(
                {
                    "error": {
                        "code": "VALIDATION_ERROR",
                        "message": "Invalid analysis request.",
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
        run, job = run_analysis_sync(
            project=project,
            dataset_version=dv,
            filters=payload.filters,
            sla_seconds=payload.sla_seconds,
            reference_workflow_id=payload.reference_workflow_id,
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

    record_audit(project.workspace_id, "analysis.run", "analysis_run", run.id)
    db.session.commit()

    return (
        jsonify(
            {
                "data": {
                    "analysis_run_id": run.id,
                    "job_id": job.id,
                    "status": job.status,
                },
                "meta": {},
            }
        ),
        202,
    )


@analytics_api_bp.get("/jobs/<jid>")
def get_job(jid: str):
    job = db.session.get(Job, jid)
    if not job:
        return (
            jsonify(
                {
                    "error": {
                        "code": "NOT_FOUND",
                        "message": "Job not found.",
                        "details": {},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            404,
        )
    _, err = require_project_role(job.project_id, min_role="viewer")
    if err:
        return jsonify(err[0]), err[1]

    return (
        jsonify(
            {
                "data": {
                    "id": job.id,
                    "type": job.type,
                    "status": job.status,
                    "progress": job.progress,
                    "result_ref_id": job.result_ref_id,
                    "error_code": job.error_code,
                    "created_at": job.created_at.isoformat(),
                    "finished_at": job.finished_at.isoformat() if job.finished_at else None,
                },
                "meta": {},
            }
        ),
        200,
    )


@analytics_api_bp.get("/analyses/<aid>/kpis")
def get_kpis(aid: str):
    run, err = _require_analysis_role(aid)
    if err:
        return jsonify(err[0]), err[1]
    return (
        jsonify({"data": get_analysis_payload(run.id, "kpis"), "meta": {"analysis_run_id": run.id}}),
        200,
    )


@analytics_api_bp.get("/analyses/<aid>/graph")
def get_graph(aid: str):
    run, err = _require_analysis_role(aid)
    if err:
        return jsonify(err[0]), err[1]
    return (
        jsonify({"data": get_analysis_payload(run.id, "graph"), "meta": {"analysis_run_id": run.id}}),
        200,
    )


@analytics_api_bp.get("/analyses/<aid>/variants")
def get_variants(aid: str):
    run, err = _require_analysis_role(aid)
    if err:
        return jsonify(err[0]), err[1]
    return (
        jsonify({"data": get_analysis_payload(run.id, "variants"), "meta": {"analysis_run_id": run.id}}),
        200,
    )


@analytics_api_bp.get("/analyses/<aid>/bottlenecks")
def get_bottlenecks(aid: str):
    run, err = _require_analysis_role(aid)
    if err:
        return jsonify(err[0]), err[1]
    return (
        jsonify({"data": get_analysis_payload(run.id, "bottlenecks"), "meta": {"analysis_run_id": run.id}}),
        200,
    )


@analytics_api_bp.get("/analyses/<aid>/performance")
def get_performance(aid: str):
    run, err = _require_analysis_role(aid)
    if err:
        return jsonify(err[0]), err[1]
    return (
        jsonify({"data": get_analysis_payload(run.id, "performance"), "meta": {"analysis_run_id": run.id}}),
        200,
    )


@analytics_api_bp.get("/analyses/<aid>/conformance")
def get_conformance(aid: str):
    run, err = _require_analysis_role(aid)
    if err:
        return jsonify(err[0]), err[1]
    return (
        jsonify({"data": get_analysis_payload(run.id, "conformance"), "meta": {"analysis_run_id": run.id}}),
        200,
    )


@analytics_api_bp.get("/analyses/<aid>/root-cause")
def get_root_cause(aid: str):
    run, err = _require_analysis_role(aid)
    if err:
        return jsonify(err[0]), err[1]
    return (
        jsonify({"data": get_analysis_payload(run.id, "root_cause"), "meta": {"analysis_run_id": run.id}}),
        200,
    )


@analytics_api_bp.get("/analyses/<aid>/cases")
def list_cases(aid: str):
    run, err = _require_analysis_role(aid)
    if err:
        return jsonify(err[0]), err[1]

    page = request.args.get("page", default=1, type=int)
    per_page = min(request.args.get("per_page", default=25, type=int), 100)
    pagination = Case.query.filter_by(
        dataset_version_id=run.dataset_version_id
    ).paginate(page=page, per_page=per_page, error_out=False)

    items = [
        {
            "id": c.id,
            "external_case_id": c.external_case_id,
            "start_at": c.start_at.isoformat() if c.start_at else None,
            "end_at": c.end_at.isoformat() if c.end_at else None,
            "completed": c.completed,
        }
        for c in pagination.items
    ]
    return (
        jsonify(
            {
                "data": items,
                "meta": {
                    "page": page,
                    "per_page": per_page,
                    "total": pagination.total,
                },
            }
        ),
        200,
    )


@analytics_api_bp.get("/analyses/<aid>/cases/<cid>")
def get_case_timeline(aid: str, cid: str):
    run, err = _require_analysis_role(aid)
    if err:
        return jsonify(err[0]), err[1]

    case_obj = Case.query.filter_by(
        id=cid, dataset_version_id=run.dataset_version_id
    ).first()
    if not case_obj:
        return (
            jsonify(
                {
                    "error": {
                        "code": "NOT_FOUND",
                        "message": "Case not found.",
                        "details": {},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            404,
        )

    events = (
        Event.query.filter_by(case_id=case_obj.id)
        .order_by(Event.event_at.asc(), Event.source_row.asc())
        .all()
    )
    return (
        jsonify(
            {
                "data": {
                    "id": case_obj.id,
                    "external_case_id": case_obj.external_case_id,
                    "completed": case_obj.completed,
                    "events": [
                        {
                            "activity": e.activity,
                            "event_at": e.event_at.isoformat(),
                            "source_row": e.source_row,
                            "resource": e.resource,
                            "cost": e.cost,
                        }
                        for e in events
                    ],
                },
                "meta": {},
            }
        ),
        200,
    )


@analytics_api_bp.post("/projects/<pid>/reference-workflows")
def save_reference_workflow(pid: str):
    project, err = require_project_role(pid, min_role="analyst")
    if err:
        return jsonify(err[0]), err[1]

    try:
        payload = ReferenceWorkflowPayload.model_validate(
            request.get_json(silent=True) or {}
        )
    except ValidationError as exc:
        return (
            jsonify(
                {
                    "error": {
                        "code": "VALIDATION_ERROR",
                        "message": "Invalid reference workflow payload.",
                        "details": {"errors": exc.errors()},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            422,
        )

    latest = (
        ReferenceWorkflow.query.filter_by(project_id=project.id)
        .order_by(ReferenceWorkflow.version.desc())
        .first()
    )
    next_ver = (latest.version + 1) if latest else 1
    wf = ReferenceWorkflow(
        project_id=project.id,
        version=next_ver,
        name=payload.name,
        allowed_transitions_json=payload.allowed_transitions,
        start_end_json={
            "starts": payload.start_activities,
            "ends": payload.end_activities,
        },
    )
    db.session.add(wf)
    db.session.flush()
    record_audit(project.workspace_id, "reference_workflow.create", "reference_workflow", wf.id)
    db.session.commit()

    return (
        jsonify(
            {
                "data": {
                    "id": wf.id,
                    "version": wf.version,
                    "name": wf.name,
                },
                "meta": {},
            }
        ),
        201,
    )


@analytics_api_bp.get("/projects/<pid>/charts")
def get_dynamic_charts(pid: str):
    """Compute interactive chart payloads dynamically for a single committed DatasetVersion."""
    project, err = require_project_role(pid, min_role="viewer")
    if err:
        return jsonify(err[0]), err[1]

    dv_id = request.args.get("dataset_version_id")
    if dv_id:
        dv = db.session.get(DatasetVersion, dv_id)
        if not dv or dv.dataset.project_id != project.id or dv.status != "committed":
            return (
                jsonify(
                    {
                        "error": {
                            "code": "NOT_FOUND",
                            "message": "Committed dataset version not found in this project.",
                            "details": {},
                        },
                        "request_id": getattr(g, "request_id", None),
                    }
                ),
                404,
            )
    else:
        from app.models.ingestion import Dataset

        dv = (
            DatasetVersion.query.join(Dataset)
            .filter(Dataset.project_id == project.id, DatasetVersion.status == "committed")
            .order_by(DatasetVersion.created_at.desc())
            .first()
        )
        if not dv:
            return (
                jsonify(
                    {
                        "data": {"available": False, "reason": "No committed dataset available."},
                        "meta": {},
                    }
                ),
                200,
            )

    date_from = request.args.get("from") or None
    date_to = request.args.get("to") or None
    filters = {}
    if date_from:
        filters["from"] = date_from
    if date_to:
        filters["to"] = date_to

    cases_meta, cases_events = load_case_events_for_version(dv.id, filters=filters)
    filtered_event_count = sum(len(evs) for evs in cases_events.values())

    # Full dataset date bounds
    all_events_q = Event.query.filter_by(dataset_version_id=dv.id)
    min_ev = all_events_q.order_by(Event.event_at.asc()).first()
    max_ev = all_events_q.order_by(Event.event_at.desc()).first()

    dfg_result = build_dfg_and_variants(cases_events)
    kpis = compute_kpis(cases_meta, cases_events, sla_seconds=project.sla_seconds)
    bottlenecks = compute_bottlenecks(dfg_result)
    performance = compute_performance(cases_events)

    return (
        jsonify(
            {
                "data": {
                    "available": True,
                    "dataset_version_id": dv.id,
                    "dataset_name": dv.dataset.name,
                    "committed_event_count": dv.row_count,
                    "filtered_event_count": filtered_event_count,
                    "filtered_case_count": len(cases_meta),
                    "date_bounds": {
                        "min_date": min_ev.event_at.strftime("%Y-%m-%d") if min_ev else None,
                        "max_date": max_ev.event_at.strftime("%Y-%m-%d") if max_ev else None,
                    },
                    "kpis": kpis,
                    "graph": {
                        "model_type": dfg_result["model_type"],
                        "nodes": dfg_result["nodes"],
                        "edges": dfg_result["edges"],
                    },
                    "variants": dfg_result["variants"],
                    "bottlenecks": bottlenecks,
                    "performance": performance,
                },
                "meta": {"filters": filters},
            }
        ),
        200,
    )
