from datetime import UTC, datetime

from app.extensions import db
from app.models.analytics import AnalysisResult, AnalysisRun, Job, ReferenceWorkflow
from app.models.core import Project
from app.models.ingestion import Case, DatasetVersion, Event
from engines.analytics.diagnostics import (
    compute_bottlenecks,
    compute_conformance,
    compute_performance,
    compute_root_cause,
)
from engines.analytics.kpis import compute_kpis
from engines.process_mining.dfg import build_dfg_and_variants


def load_case_events_for_version(
    dataset_version_id: str, filters: dict | None = None
) -> tuple[list[dict], dict[str, list[dict]]]:
    """Load cases and events for a DatasetVersion, applying optional cohort & date filters."""
    filters = filters or {}
    act_filter = set(filters.get("activities") or [])
    res_filter = set(filters.get("resources") or [])
    date_from_str = filters.get("from")
    date_to_str = filters.get("to")

    date_from = (
        datetime.fromisoformat(f"{date_from_str}T00:00:00+00:00")
        if date_from_str
        else None
    )
    date_to = (
        datetime.fromisoformat(f"{date_to_str}T23:59:59+00:00")
        if date_to_str
        else None
    )

    cases = Case.query.filter_by(dataset_version_id=dataset_version_id).all()
    events = (
        Event.query.filter_by(dataset_version_id=dataset_version_id)
        .order_by(Event.event_at.asc(), Event.source_row.asc())
        .all()
    )

    events_by_case: dict[str, list[dict]] = {}
    for ev in events:
        ev_at = ev.event_at
        if ev_at.tzinfo is None:
            ev_at = ev_at.replace(tzinfo=UTC)
        if date_from and ev_at < date_from:
            continue
        if date_to and ev_at > date_to:
            continue
        if act_filter and ev.activity not in act_filter:
            continue
        if res_filter and ev.resource not in res_filter:
            continue
        events_by_case.setdefault(ev.case_id, []).append(
            {
                "activity": ev.activity,
                "event_at": ev_at,
                "source_row": ev.source_row,
                "resource": ev.resource,
                "lifecycle": ev.lifecycle,
                "cost": ev.cost,
                "attributes_json": ev.attributes_json or {},
            }
        )

    cases_meta = []
    filtered_events: dict[str, list[dict]] = {}
    for c in cases:
        evs = events_by_case.get(c.id, [])
        if not evs:
            continue
        cases_meta.append(
            {
                "case_id": c.id,
                "external_case_id": c.external_case_id,
                "completed": c.completed,
                "attributes_json": c.attributes_json or {},
            }
        )
        filtered_events[c.id] = evs

    return cases_meta, filtered_events


def run_analysis_sync(
    project: Project,
    dataset_version: DatasetVersion,
    filters: dict | None = None,
    sla_seconds: int | None = None,
    reference_workflow_id: str | None = None,
) -> tuple[AnalysisRun, Job]:
    """Execute full process mining and diagnostic analysis and persist results."""
    if dataset_version.status != "committed":
        raise ValueError("Dataset version must be committed before running analysis.")

    effective_sla = sla_seconds if sla_seconds is not None else project.sla_seconds
    job = Job(
        project_id=project.id,
        type="analysis",
        status="running",
        progress=10,
    )
    db.session.add(job)
    db.session.flush()

    run = AnalysisRun(
        project_id=project.id,
        dataset_version_id=dataset_version.id,
        parameters_json={
            "filters": filters or {},
            "sla_seconds": effective_sla,
            "reference_workflow_id": reference_workflow_id,
        },
        engine_version="1.0.0",
        status="running",
    )
    db.session.add(run)
    db.session.flush()

    cases_meta, cases_events = load_case_events_for_version(
        dataset_version.id, filters=filters
    )

    dfg_result = build_dfg_and_variants(cases_events)
    kpis = compute_kpis(cases_meta, cases_events, sla_seconds=effective_sla)
    bottlenecks = compute_bottlenecks(dfg_result)
    performance = compute_performance(cases_events)
    root_cause = compute_root_cause(cases_meta, cases_events)

    # Conformance: use explicit reference workflow or default to top variant if none
    ref_wf = (
        db.session.get(ReferenceWorkflow, reference_workflow_id)
        if reference_workflow_id
        else ReferenceWorkflow.query.filter_by(project_id=project.id)
        .order_by(ReferenceWorkflow.version.desc())
        .first()
    )
    if ref_wf:
        conformance = compute_conformance(
            cases_events,
            allowed_transitions=ref_wf.allowed_transitions_json,
            allowed_starts=(ref_wf.start_end_json or {}).get("starts"),
            allowed_ends=(ref_wf.start_end_json or {}).get("ends"),
        )
    elif dfg_result["variants"]:
        top_seq = dfg_result["variants"][0]["sequence"]
        top_transitions = [[top_seq[i], top_seq[i + 1]] for i in range(len(top_seq) - 1)]
        conformance = compute_conformance(
            cases_events,
            allowed_transitions=top_transitions,
            allowed_starts=[top_seq[0]],
            allowed_ends=[top_seq[-1]],
        )
        conformance["note"] = (
            "Auto-compared against most frequent variant (no custom reference workflow saved)."
        )
    else:
        conformance = compute_conformance(cases_events, [])

    payloads = {
        "kpis": kpis,
        "graph": {
            "model_type": dfg_result["model_type"],
            "nodes": dfg_result["nodes"],
            "edges": dfg_result["edges"],
            "start_activities": dfg_result["start_activities"],
            "end_activities": dfg_result["end_activities"],
        },
        "variants": {"items": dfg_result["variants"]},
        "bottlenecks": bottlenecks,
        "performance": performance,
        "root_cause": root_cause,
        "conformance": conformance,
    }

    for rtype, payload in payloads.items():
        db.session.add(
            AnalysisResult(
                analysis_run_id=run.id,
                result_type=rtype,
                payload_json=payload,
            )
        )

    run.status = "completed"
    job.status = "completed"
    job.progress = 100
    job.result_ref_id = run.id
    job.finished_at = datetime.now(UTC)
    db.session.commit()
    return run, job


def get_analysis_payload(analysis_run_id: str, result_type: str) -> dict | None:
    res = AnalysisResult.query.filter_by(
        analysis_run_id=analysis_run_id, result_type=result_type
    ).first()
    return res.payload_json if res else None
