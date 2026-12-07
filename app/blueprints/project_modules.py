from flask import Blueprint, abort, render_template, request, session
from flask_login import login_required

from app.extensions import db
from app.models.analytics import AnalysisRun
from app.models.core import Project
from app.models.ingestion import Dataset, DatasetVersion
from app.models.ml import ModelRun
from app.models.modules import Report, Scenario, SimulationRun
from app.services.ai_service import build_recommendations_for_run, get_ai_status
from app.services.analysis import get_analysis_payload, load_case_events_for_version
from app.services.authorization import has_workspace_role
from engines.analytics.diagnostics import (
    compute_bottlenecks,
    compute_conformance,
    compute_performance,
    compute_root_cause,
)
from engines.analytics.kpis import compute_kpis
from engines.process_mining.dfg import build_dfg_and_variants

project_modules_bp = Blueprint("project_modules", __name__)


def _load_authorized_project(pid: str) -> Project:
    project = db.session.get(Project, pid)
    if not project:
        abort(404)
    if not has_workspace_role(project.workspace_id, "viewer"):
        abort(403)
    return project


def _committed_versions(pid: str) -> list[DatasetVersion]:
    return (
        DatasetVersion.query.join(Dataset)
        .filter(Dataset.project_id == pid, DatasetVersion.status == "committed")
        .order_by(DatasetVersion.created_at.desc())
        .all()
    )


def _resolve_selected_dv(pid: str) -> tuple[list[DatasetVersion], DatasetVersion | None]:
    """Resolve the active DatasetVersion independently (never combining datasets)."""
    versions = _committed_versions(pid)
    if not versions:
        return [], None

    valid_ids = {v.id: v for v in versions}
    req_dv = request.args.get("dv")
    if req_dv and req_dv in valid_ids:
        session[f"selected_dv_{pid}"] = req_dv
        return versions, valid_ids[req_dv]

    sess_dv = session.get(f"selected_dv_{pid}")
    if sess_dv and sess_dv in valid_ids:
        return versions, valid_ids[sess_dv]

    # Default to most recently committed dataset
    session[f"selected_dv_{pid}"] = versions[0].id
    return versions, versions[0]


def _latest_analysis(pid: str, dv_id: str | None = None) -> AnalysisRun | None:
    q = AnalysisRun.query.filter_by(project_id=pid, status="completed")
    if dv_id:
        q = q.filter_by(dataset_version_id=dv_id)
    return q.order_by(AnalysisRun.created_at.desc()).first()


def _compute_dynamic_slice(project: Project, dv: DatasetVersion | None) -> dict:
    """Compute filtered analytics dynamically for the selected DatasetVersion."""
    date_from = request.args.get("from") or None
    date_to = request.args.get("to") or None
    if not dv:
        return {
            "date_from": date_from,
            "date_to": date_to,
            "kpis": None,
            "graph": None,
            "variants": None,
            "bottlenecks": None,
            "performance": None,
            "root_cause": None,
            "filtered_event_count": 0,
        }

    filters = {}
    if date_from:
        filters["from"] = date_from
    if date_to:
        filters["to"] = date_to

    cases_meta, cases_events = load_case_events_for_version(dv.id, filters=filters)
    filtered_event_count = sum(len(evs) for evs in cases_events.values())
    dfg_result = build_dfg_and_variants(cases_events)
    kpis = compute_kpis(cases_meta, cases_events, sla_seconds=project.sla_seconds)
    bottlenecks = compute_bottlenecks(dfg_result)
    performance = compute_performance(cases_events)
    root_cause = compute_root_cause(cases_meta, cases_events)

    return {
        "date_from": date_from,
        "date_to": date_to,
        "kpis": kpis,
        "graph": {
            "model_type": dfg_result["model_type"],
            "nodes": dfg_result["nodes"],
            "edges": dfg_result["edges"],
        },
        "variants": {"items": dfg_result["variants"]},
        "bottlenecks": bottlenecks,
        "performance": performance,
        "root_cause": root_cause,
        "filtered_event_count": filtered_event_count,
    }


@project_modules_bp.get("/projects/<pid>")
@login_required
def project_overview_page(pid: str):
    project = _load_authorized_project(pid)
    committed_versions, selected_dv = _resolve_selected_dv(pid)
    latest_run = _latest_analysis(pid, selected_dv.id if selected_dv else None)
    ctx = _compute_dynamic_slice(project, selected_dv)
    return render_template(
        "dashboard/project_shell.html",
        project=project,
        committed_versions=committed_versions,
        selected_dv=selected_dv,
        latest_run=latest_run,
        **ctx,
    )


@project_modules_bp.get("/projects/<pid>/data")
@login_required
def data_manager_page(pid: str):
    project = _load_authorized_project(pid)
    committed_versions, selected_dv = _resolve_selected_dv(pid)
    datasets = (
        Dataset.query.filter_by(project_id=pid)
        .order_by(Dataset.created_at.desc())
        .all()
    )
    return render_template(
        "dashboard/data.html",
        project=project,
        datasets=datasets,
        committed_versions=committed_versions,
        selected_dv=selected_dv,
    )


@project_modules_bp.get("/projects/<pid>/explorer")
@login_required
def explorer_page(pid: str):
    project = _load_authorized_project(pid)
    committed_versions, selected_dv = _resolve_selected_dv(pid)
    ctx = _compute_dynamic_slice(project, selected_dv)
    return render_template(
        "dashboard/explorer.html",
        project=project,
        committed_versions=committed_versions,
        selected_dv=selected_dv,
        **ctx,
    )


@project_modules_bp.get("/projects/<pid>/variants")
@login_required
def variants_page(pid: str):
    project = _load_authorized_project(pid)
    committed_versions, selected_dv = _resolve_selected_dv(pid)
    ctx = _compute_dynamic_slice(project, selected_dv)
    return render_template(
        "dashboard/variants.html",
        project=project,
        committed_versions=committed_versions,
        selected_dv=selected_dv,
        **ctx,
    )


@project_modules_bp.get("/projects/<pid>/performance")
@login_required
def performance_page(pid: str):
    project = _load_authorized_project(pid)
    committed_versions, selected_dv = _resolve_selected_dv(pid)
    ctx = _compute_dynamic_slice(project, selected_dv)
    return render_template(
        "dashboard/performance.html",
        project=project,
        committed_versions=committed_versions,
        selected_dv=selected_dv,
        **ctx,
    )


@project_modules_bp.get("/projects/<pid>/bottlenecks")
@login_required
def bottlenecks_page(pid: str):
    project = _load_authorized_project(pid)
    committed_versions, selected_dv = _resolve_selected_dv(pid)
    ctx = _compute_dynamic_slice(project, selected_dv)
    return render_template(
        "dashboard/bottlenecks.html",
        project=project,
        committed_versions=committed_versions,
        selected_dv=selected_dv,
        **ctx,
    )


@project_modules_bp.get("/projects/<pid>/conformance")
@login_required
def conformance_page(pid: str):
    project = _load_authorized_project(pid)
    committed_versions, selected_dv = _resolve_selected_dv(pid)
    latest_run = _latest_analysis(pid, selected_dv.id if selected_dv else None)
    conformance = None
    if latest_run:
        conformance = get_analysis_payload(latest_run.id, "conformance")
    elif selected_dv:
        ctx = _compute_dynamic_slice(project, selected_dv)
        variants = (ctx["variants"] or {}).get("items", [])
        if variants:
            _, cases_events = load_case_events_for_version(selected_dv.id)
            top_seq = variants[0]["sequence"]
            transitions = [[top_seq[i], top_seq[i + 1]] for i in range(len(top_seq) - 1)]
            conformance = compute_conformance(
                cases_events,
                allowed_transitions=transitions,
                allowed_starts=[top_seq[0]],
                allowed_ends=[top_seq[-1]],
            )
            conformance["note"] = "Auto-compared against most frequent variant for selected dataset."
    return render_template(
        "dashboard/conformance.html",
        project=project,
        committed_versions=committed_versions,
        selected_dv=selected_dv,
        conformance=conformance,
    )


@project_modules_bp.get("/projects/<pid>/anomalies")
@login_required
def anomalies_page(pid: str):
    project = _load_authorized_project(pid)
    committed_versions, selected_dv = _resolve_selected_dv(pid)
    q = ModelRun.query.filter_by(project_id=pid, model_type="anomaly_detection")
    if selected_dv:
        q = q.filter_by(dataset_version_id=selected_dv.id)
    model_run = q.order_by(ModelRun.created_at.desc()).first()
    return render_template(
        "dashboard/anomalies.html",
        project=project,
        committed_versions=committed_versions,
        selected_dv=selected_dv,
        model_run=model_run,
    )


@project_modules_bp.get("/projects/<pid>/predictions")
@login_required
def predictions_page(pid: str):
    project = _load_authorized_project(pid)
    committed_versions, selected_dv = _resolve_selected_dv(pid)
    q_rt = ModelRun.query.filter_by(project_id=pid, model_type="remaining_time")
    q_sla = ModelRun.query.filter_by(project_id=pid, model_type="sla_classification")
    q_mk = ModelRun.query.filter_by(project_id=pid, model_type="next_activity")
    if selected_dv:
        q_rt = q_rt.filter_by(dataset_version_id=selected_dv.id)
        q_sla = q_sla.filter_by(dataset_version_id=selected_dv.id)
        q_mk = q_mk.filter_by(dataset_version_id=selected_dv.id)
    rt_run = q_rt.order_by(ModelRun.created_at.desc()).first()
    sla_run = q_sla.order_by(ModelRun.created_at.desc()).first()
    markov_run = q_mk.order_by(ModelRun.created_at.desc()).first()

    activities = []
    if selected_dv:
        ctx = _compute_dynamic_slice(project, selected_dv)
        activities = [a["activity"] for a in (ctx["performance"] or {}).get("activities", [])]

    return render_template(
        "dashboard/predictions.html",
        project=project,
        committed_versions=committed_versions,
        selected_dv=selected_dv,
        model_run=rt_run,
        sla_run=sla_run,
        markov_run=markov_run,
        activities=activities,
    )


@project_modules_bp.get("/projects/<pid>/simulation")
@login_required
def simulation_page(pid: str):
    project = _load_authorized_project(pid)
    committed_versions, selected_dv = _resolve_selected_dv(pid)
    latest_run = _latest_analysis(pid, selected_dv.id if selected_dv else None)
    sim_runs = (
        SimulationRun.query.join(Scenario)
        .filter(Scenario.project_id == pid)
        .order_by(SimulationRun.created_at.desc())
        .limit(5)
        .all()
    )
    return render_template(
        "dashboard/simulation.html",
        project=project,
        committed_versions=committed_versions,
        selected_dv=selected_dv,
        latest_run=latest_run,
        sim_runs=sim_runs,
    )


@project_modules_bp.get("/projects/<pid>/ai")
@login_required
def ai_page(pid: str):
    project = _load_authorized_project(pid)
    committed_versions, selected_dv = _resolve_selected_dv(pid)
    latest_run = _latest_analysis(pid, selected_dv.id if selected_dv else None)
    recommendations = (
        build_recommendations_for_run(latest_run.id) if latest_run else []
    )
    return render_template(
        "dashboard/ai.html",
        project=project,
        committed_versions=committed_versions,
        selected_dv=selected_dv,
        recommendations=recommendations,
        ai_status=get_ai_status(),
    )


@project_modules_bp.get("/projects/<pid>/reports")
@login_required
def reports_page(pid: str):
    from app.services.reporting import REPORT_TYPES

    project = _load_authorized_project(pid)
    committed_versions, selected_dv = _resolve_selected_dv(pid)
    analyses = (
        AnalysisRun.query.filter_by(project_id=pid, status="completed")
        .order_by(AnalysisRun.created_at.desc())
        .limit(20)
        .all()
    )
    latest_run = _latest_analysis(pid, selected_dv.id if selected_dv else None)
    reports = (
        Report.query.filter_by(project_id=pid)
        .order_by(Report.created_at.desc())
        .all()
    )
    return render_template(
        "dashboard/reports.html",
        project=project,
        committed_versions=committed_versions,
        selected_dv=selected_dv,
        analyses=analyses,
        latest_run=latest_run,
        reports=reports,
        report_types=REPORT_TYPES,
    )
