import io

from flask import Blueprint, g, jsonify, request, send_file
from flask_login import current_user
from pydantic import BaseModel, Field, ValidationError

from app.extensions import db
from app.models.analytics import AnalysisRun
from app.models.ingestion import DatasetVersion
from app.models.modules import Report, Scenario, SimulationRun
from app.services.ai_service import answer_question, build_recommendations_for_run
from app.services.analysis import get_analysis_payload, run_analysis_sync
from app.services.authorization import record_audit, require_project_role
from app.services.reporting import (
    delete_report_and_artifact,
    generate_report,
    resolve_report_path,
)
from engines.simulation.simulator import run_what_if_simulation

modules_api_bp = Blueprint("modules_api", __name__)


class ScenarioCreatePayload(BaseModel):
    analysis_run_id: str
    name: str = Field(min_length=1, max_length=120)
    parameters: dict = Field(default_factory=dict)


class SimulationRunPayload(BaseModel):
    seed: int = Field(default=42)
    replications: int = Field(default=30, ge=1, le=200)


class AIChatPayload(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    analysis_run_id: str | None = None


class ReportCreatePayload(BaseModel):
    analysis_run_id: str | None = None
    dataset_version_id: str | None = None
    format: str = Field(default="pdf", pattern="^(pdf|csv|xlsx)$")
    report_type: str = Field(default="executive_summary")
    title: str | None = Field(default=None, max_length=200)
    organization: str | None = Field(default=None, max_length=120)
    date_from: str | None = None
    date_to: str | None = None
    sections: list[str] | None = None


@modules_api_bp.get("/projects/<pid>/scenarios")
def list_scenarios(pid: str):
    _, err = require_project_role(pid, min_role="viewer")
    if err:
        return jsonify(err[0]), err[1]

    items = (
        Scenario.query.filter_by(project_id=pid)
        .order_by(Scenario.created_at.desc())
        .all()
    )
    return (
        jsonify(
            {
                "data": [
                    {
                        "id": s.id,
                        "name": s.name,
                        "analysis_run_id": s.analysis_run_id,
                        "parameters": s.parameters_json,
                        "created_at": s.created_at.isoformat(),
                    }
                    for s in items
                ],
                "meta": {"count": len(items)},
            }
        ),
        200,
    )


@modules_api_bp.post("/projects/<pid>/scenarios")
def create_scenario(pid: str):
    project, err = require_project_role(pid, min_role="analyst")
    if err:
        return jsonify(err[0]), err[1]

    try:
        payload = ScenarioCreatePayload.model_validate(
            request.get_json(silent=True) or {}
        )
    except ValidationError as exc:
        return (
            jsonify(
                {
                    "error": {
                        "code": "VALIDATION_ERROR",
                        "message": "Invalid scenario payload.",
                        "details": {"errors": exc.errors()},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            422,
        )

    run = db.session.get(AnalysisRun, payload.analysis_run_id)
    if not run or run.project_id != project.id:
        return (
            jsonify(
                {
                    "error": {
                        "code": "NOT_FOUND",
                        "message": "Analysis run not found in this project.",
                        "details": {},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            404,
        )

    scen = Scenario(
        project_id=project.id,
        analysis_run_id=run.id,
        name=payload.name.strip(),
        parameters_json=payload.parameters,
    )
    db.session.add(scen)
    db.session.flush()
    record_audit(project.workspace_id, "scenario.create", "scenario", scen.id)
    db.session.commit()

    return (
        jsonify(
            {
                "data": {
                    "id": scen.id,
                    "name": scen.name,
                    "analysis_run_id": scen.analysis_run_id,
                    "parameters": scen.parameters_json,
                },
                "meta": {},
            }
        ),
        201,
    )


@modules_api_bp.post("/scenarios/<sid>/run")
def execute_simulation(sid: str):
    scen = db.session.get(Scenario, sid)
    if not scen:
        return (
            jsonify(
                {
                    "error": {
                        "code": "NOT_FOUND",
                        "message": "Scenario not found.",
                        "details": {},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            404,
        )
    project, err = require_project_role(scen.project_id, min_role="analyst")
    if err:
        return jsonify(err[0]), err[1]

    try:
        payload = SimulationRunPayload.model_validate(
            request.get_json(silent=True) or {}
        )
    except ValidationError as exc:
        return (
            jsonify(
                {
                    "error": {
                        "code": "VALIDATION_ERROR",
                        "message": "Invalid simulation run payload.",
                        "details": {"errors": exc.errors()},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            422,
        )

    graph = get_analysis_payload(scen.analysis_run_id, "graph") or {}
    kpis = get_analysis_payload(scen.analysis_run_id, "kpis") or {}

    try:
        result = run_what_if_simulation(
            graph_payload=graph,
            kpis_payload=kpis,
            scenario_params=scen.parameters_json,
            seed=payload.seed,
            replications=payload.replications,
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

    sim_run = SimulationRun(
        scenario_id=scen.id,
        seed=payload.seed,
        replications=payload.replications,
        result_json=result,
        status="completed",
    )
    db.session.add(sim_run)
    db.session.flush()
    record_audit(project.workspace_id, "simulation.run", "simulation_run", sim_run.id)
    db.session.commit()

    return (
        jsonify(
            {
                "data": {
                    "simulation_run_id": sim_run.id,
                    "status": sim_run.status,
                    **result,
                },
                "meta": {},
            }
        ),
        201,
    )


@modules_api_bp.get("/simulations/<rid>")
def get_simulation(rid: str):
    sim_run = db.session.get(SimulationRun, rid)
    if not sim_run:
        return (
            jsonify(
                {
                    "error": {
                        "code": "NOT_FOUND",
                        "message": "Simulation run not found.",
                        "details": {},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            404,
        )
    _, err = require_project_role(sim_run.scenario.project_id, min_role="viewer")
    if err:
        return jsonify(err[0]), err[1]

    return (
        jsonify(
            {
                "data": {
                    "id": sim_run.id,
                    "scenario_id": sim_run.scenario_id,
                    "seed": sim_run.seed,
                    "replications": sim_run.replications,
                    "status": sim_run.status,
                    **sim_run.result_json,
                },
                "meta": {},
            }
        ),
        200,
    )


@modules_api_bp.get("/analyses/<aid>/recommendations")
def get_recommendations(aid: str):
    run = db.session.get(AnalysisRun, aid)
    if not run:
        return (
            jsonify(
                {
                    "error": {
                        "code": "NOT_FOUND",
                        "message": "Analysis run not found.",
                        "details": {},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            404,
        )
    _, err = require_project_role(run.project_id, min_role="viewer")
    if err:
        return jsonify(err[0]), err[1]

    recs = build_recommendations_for_run(run.id)
    return jsonify({"data": recs, "meta": {"count": len(recs)}}), 200


@modules_api_bp.post("/projects/<pid>/ai/chat")
def ai_chat(pid: str):
    project, err = require_project_role(pid, min_role="viewer")
    if err:
        return jsonify(err[0]), err[1]

    try:
        payload = AIChatPayload.model_validate(request.get_json(silent=True) or {})
    except ValidationError as exc:
        return (
            jsonify(
                {
                    "error": {
                        "code": "VALIDATION_ERROR",
                        "message": "Invalid AI chat payload.",
                        "details": {"errors": exc.errors()},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            422,
        )

    run = (
        db.session.get(AnalysisRun, payload.analysis_run_id)
        if payload.analysis_run_id
        else AnalysisRun.query.filter_by(project_id=project.id, status="completed")
        .order_by(AnalysisRun.created_at.desc())
        .first()
    )
    if run and run.project_id != project.id:
        run = None

    resp = answer_question(
        project_id=project.id,
        user_id=current_user.id if current_user.is_authenticated else None,
        question=payload.question,
        analysis_run=run,
    )
    return jsonify({"data": resp, "meta": {}}), 200


@modules_api_bp.get("/projects/<pid>/reports")
def list_reports(pid: str):
    _, err = require_project_role(pid, min_role="viewer")
    if err:
        return jsonify(err[0]), err[1]

    reports = (
        Report.query.filter_by(project_id=pid)
        .order_by(Report.created_at.desc())
        .all()
    )
    return (
        jsonify(
            {
                "data": [
                    {
                        "id": r.id,
                        "title": r.title,
                        "report_type": r.report_type,
                        "analysis_run_id": r.analysis_run_id,
                        "dataset_version_id": r.dataset_version_id,
                        "format": r.format,
                        "status": r.status,
                        "metadata": r.metadata_json,
                        "created_at": r.created_at.isoformat(),
                    }
                    for r in reports
                ],
                "meta": {"count": len(reports)},
            }
        ),
        200,
    )


@modules_api_bp.post("/projects/<pid>/reports")
def create_report(pid: str):
    project, err = require_project_role(pid, min_role="analyst")
    if err:
        return jsonify(err[0]), err[1]

    try:
        payload = ReportCreatePayload.model_validate(
            request.get_json(silent=True) or {}
        )
    except ValidationError as exc:
        return (
            jsonify(
                {
                    "error": {
                        "code": "VALIDATION_ERROR",
                        "message": "Invalid report payload.",
                        "details": {"errors": exc.errors()},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            422,
        )

    run = (
        db.session.get(AnalysisRun, payload.analysis_run_id)
        if payload.analysis_run_id
        else None
    )
    if run and run.project_id != project.id:
        run = None

    if not run and payload.dataset_version_id:
        dv = db.session.get(DatasetVersion, payload.dataset_version_id)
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
        filters = {}
        if payload.date_from:
            filters["from"] = payload.date_from
        if payload.date_to:
            filters["to"] = payload.date_to
        run, _ = run_analysis_sync(project=project, dataset_version=dv, filters=filters)

    if not run:
        return (
            jsonify(
                {
                    "error": {
                        "code": "NOT_FOUND",
                        "message": "Provide a valid analysis_run_id or committed dataset_version_id.",
                        "details": {},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            404,
        )

    rep = generate_report(
        project=project,
        analysis_run=run,
        fmt=payload.format,
        report_type=payload.report_type,
        title=payload.title,
        organization=payload.organization,
        sections=payload.sections,
        created_by=current_user.id if current_user.is_authenticated else None,
    )
    record_audit(project.workspace_id, "report.generate", "report", rep.id)
    db.session.commit()

    return (
        jsonify(
            {
                "data": {
                    "id": rep.id,
                    "title": rep.title,
                    "report_type": rep.report_type,
                    "format": rep.format,
                    "status": rep.status,
                    "metadata": rep.metadata_json,
                    "download_url": f"/api/v1/reports/{rep.id}/download",
                    "preview_url": f"/api/v1/reports/{rep.id}/preview",
                },
                "meta": {},
            }
        ),
        201,
    )


@modules_api_bp.get("/reports/<rid>")
def get_report_metadata(rid: str):
    rep = db.session.get(Report, rid)
    if not rep:
        return (
            jsonify(
                {
                    "error": {"code": "NOT_FOUND", "message": "Report not found.", "details": {}},
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            404,
        )
    _, err = require_project_role(rep.project_id, min_role="viewer")
    if err:
        return jsonify(err[0]), err[1]
    return (
        jsonify(
            {
                "data": {
                    "id": rep.id,
                    "title": rep.title,
                    "report_type": rep.report_type,
                    "format": rep.format,
                    "status": rep.status,
                    "metadata": rep.metadata_json,
                    "created_at": rep.created_at.isoformat(),
                },
                "meta": {},
            }
        ),
        200,
    )


@modules_api_bp.get("/reports/<rid>/preview")
def preview_report(rid: str):
    rep = db.session.get(Report, rid)
    if not rep:
        return (
            jsonify(
                {
                    "error": {"code": "NOT_FOUND", "message": "Report not found.", "details": {}},
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            404,
        )
    _, err = require_project_role(rep.project_id, min_role="viewer")
    if err:
        return jsonify(err[0]), err[1]

    path = resolve_report_path(rep.storage_key)
    with open(path, "rb") as f:
        data = io.BytesIO(f.read())
    if rep.format == "pdf":
        resp = send_file(data, as_attachment=False, mimetype="application/pdf")
        resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        resp.headers["Pragma"] = "no-cache"
        resp.headers["Expires"] = "0"
        return resp
    return jsonify({"data": {"id": rep.id, "title": rep.title, "metadata": rep.metadata_json}, "meta": {}}), 200


@modules_api_bp.get("/reports/<rid>/download")
def download_report(rid: str):
    rep = db.session.get(Report, rid)
    if not rep:
        return (
            jsonify(
                {
                    "error": {
                        "code": "NOT_FOUND",
                        "message": "Report not found.",
                        "details": {},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            404,
        )
    _, err = require_project_role(rep.project_id, min_role="viewer")
    if err:
        return jsonify(err[0]), err[1]

    path = resolve_report_path(rep.storage_key)
    with open(path, "rb") as f:
        data = io.BytesIO(f.read())
    resp = send_file(
        data,
        as_attachment=True,
        download_name=f"processiq_report_{rep.id[:8]}.{rep.format}",
    )
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    resp.headers["Pragma"] = "no-cache"
    resp.headers["Expires"] = "0"
    return resp


@modules_api_bp.delete("/reports/<rid>")
def delete_report(rid: str):
    rep = db.session.get(Report, rid)
    if not rep:
        return (
            jsonify(
                {
                    "error": {"code": "NOT_FOUND", "message": "Report not found.", "details": {}},
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            404,
        )
    project, err = require_project_role(rep.project_id, min_role="analyst")
    if err:
        return jsonify(err[0]), err[1]

    delete_report_and_artifact(rep)
    record_audit(project.workspace_id, "report.delete", "report", rid)
    db.session.commit()
    return jsonify({"data": {"deleted": rid}, "meta": {}}), 200
