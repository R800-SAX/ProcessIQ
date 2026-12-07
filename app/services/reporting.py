import os
import re
import uuid
from datetime import UTC, datetime

import numpy as np
import pandas as pd
from flask import current_app

from app.extensions import db
from app.models.analytics import AnalysisRun
from app.models.core import Project
from app.models.ingestion import DatasetVersion, ValidationIssue
from app.models.ml import ModelRun
from app.models.modules import Report, Scenario, SimulationRun
from app.services.ai_service import get_ai_status
from app.services.analysis import get_analysis_payload, load_case_events_for_version
from app.services.report_excel import build_excel_report
from app.services.report_pdf import build_pdf_report
from engines.recommendations.rules import generate_deterministic_recommendations

FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")

REPORT_TYPES = {
    "executive_summary": {
        "label": "Executive Summary Report",
        "sections": [
            "executive_summary",
            "kpi_dashboard",
            "bottleneck_analysis",
            "recommendations",
            "methodology",
        ],
    },
    "detailed_analytics": {
        "label": "Detailed Business Analytics Report",
        "sections": [
            "executive_summary",
            "dataset_overview",
            "kpi_dashboard",
            "process_discovery",
            "performance_analytics",
            "bottleneck_analysis",
            "resource_performance",
            "recommendations",
            "methodology",
        ],
    },
    "ml_evaluation": {
        "label": "Machine Learning Evaluation Report",
        "sections": [
            "executive_summary",
            "dataset_overview",
            "anomaly_detection",
            "predictive_analytics",
            "methodology",
        ],
    },
    "bottleneck_optimization": {
        "label": "Bottleneck and Process Optimization Report",
        "sections": [
            "executive_summary",
            "process_discovery",
            "bottleneck_analysis",
            "resource_performance",
            "simulation",
            "recommendations",
            "methodology",
        ],
    },
    "complete_bi": {
        "label": "Complete Business Intelligence Report",
        "sections": [
            "executive_summary",
            "dataset_overview",
            "kpi_dashboard",
            "process_discovery",
            "performance_analytics",
            "bottleneck_analysis",
            "resource_performance",
            "anomaly_detection",
            "predictive_analytics",
            "simulation",
            "recommendations",
            "methodology",
        ],
    },
}


def sanitize_spreadsheet_cell(value):
    """Prevent CSV/XLSX formula injection by prefixing dangerous leading characters."""
    if isinstance(value, str) and value.startswith(FORMULA_PREFIXES):
        return "'" + value
    return value


def _reports_dir() -> str:
    d = os.path.join(current_app.instance_path, "reports")
    os.makedirs(d, exist_ok=True)
    return d


def resolve_report_path(storage_key: str) -> str:
    if not re.fullmatch(r"[a-f0-9]{32}\.(pdf|csv|xlsx)", storage_key):
        raise ValueError("Invalid report storage key.")
    return os.path.join(_reports_dir(), storage_key)


def generate_report(
    project: Project,
    analysis_run: AnalysisRun,
    fmt: str,
    report_type: str = "executive_summary",
    title: str | None = None,
    organization: str | None = None,
    sections: list[str] | None = None,
    created_by: str | None = None,
) -> Report:
    """Generate a corporate PDF, multi-sheet Excel, or formula-safe CSV report."""
    fmt = fmt.lower().strip()
    if fmt not in {"pdf", "csv", "xlsx"}:
        raise ValueError("Supported report formats are pdf, csv, xlsx.")

    rt_meta = REPORT_TYPES.get(report_type, REPORT_TYPES["executive_summary"])
    selected_sections = sections if sections else rt_meta["sections"]
    report_title = (title or f"{project.name} — {rt_meta['label']}").strip()[:200]

    dv = db.session.get(DatasetVersion, analysis_run.dataset_version_id)
    kpis = get_analysis_payload(analysis_run.id, "kpis") or {}
    graph = get_analysis_payload(analysis_run.id, "graph") or {}
    bottlenecks = get_analysis_payload(analysis_run.id, "bottlenecks") or {}
    variants = get_analysis_payload(analysis_run.id, "variants") or {}
    performance = get_analysis_payload(analysis_run.id, "performance") or {}
    recs = generate_deterministic_recommendations(kpis, bottlenecks, variants, performance)

    # Load case-level summary for avg cycle time & Excel Case Analysis sheet
    filters = (analysis_run.parameters_json or {}).get("filters") or {}
    cases_meta, cases_events = load_case_events_for_version(
        analysis_run.dataset_version_id, filters=filters
    )
    durations_h = []
    case_rows = []
    all_timestamps = []
    for c in cases_meta:
        evs = cases_events.get(c["case_id"], [])
        if not evs:
            continue
        dur_h = max((evs[-1]["event_at"] - evs[0]["event_at"]).total_seconds(), 0.0) / 3600.0
        durations_h.append(dur_h)
        all_timestamps.extend([evs[0]["event_at"], evs[-1]["event_at"]])
        case_rows.append(
            [c["external_case_id"], str(c["completed"]), len(evs), round(dur_h, 2)]
        )
    avg_cycle_hours = float(np.mean(durations_h)) if durations_h else 0.0
    event_count = sum(len(evs) for evs in cases_events.values())

    anom_run = (
        ModelRun.query.filter_by(
            project_id=project.id,
            dataset_version_id=analysis_run.dataset_version_id,
            model_type="anomaly_detection",
            status="completed",
        )
        .order_by(ModelRun.created_at.desc())
        .first()
    )
    rt_run = (
        ModelRun.query.filter_by(
            project_id=project.id,
            dataset_version_id=analysis_run.dataset_version_id,
            model_type="remaining_time",
            status="completed",
        )
        .order_by(ModelRun.created_at.desc())
        .first()
    )
    sla_run = (
        ModelRun.query.filter_by(
            project_id=project.id,
            dataset_version_id=analysis_run.dataset_version_id,
            model_type="sla_classification",
            status="completed",
        )
        .order_by(ModelRun.created_at.desc())
        .first()
    )
    sim_run = (
        SimulationRun.query.join(Scenario)
        .filter(
            Scenario.project_id == project.id,
            Scenario.analysis_run_id == analysis_run.id,
            SimulationRun.status == "completed",
        )
        .order_by(SimulationRun.created_at.desc())
        .first()
    )

    issues_err = ValidationIssue.query.filter_by(
        dataset_version_id=analysis_run.dataset_version_id, severity="error"
    ).count()
    issues_warn = ValidationIssue.query.filter_by(
        dataset_version_id=analysis_run.dataset_version_id, severity="warning"
    ).count()

    date_range_str = (
        f"{min(all_timestamps).strftime('%Y-%m-%d')} to {max(all_timestamps).strftime('%Y-%m-%d')}"
        if all_timestamps
        else "—"
    )
    sla_rule_str = (
        f"{project.sla_seconds / 3600:.1f} hours (project)"
        if project.sla_seconds
        else ("Per-case sla_hours" if kpis.get("sla_breach_rate") is not None else "Not configured")
    )

    report_id = str(uuid.uuid4())
    key = f"{uuid.uuid4().hex}.{fmt}"
    path = resolve_report_path(key)
    generated_at = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    ai_status = get_ai_status()

    ctx = {
        "report_id": report_id,
        "title": report_title,
        "report_type": report_type,
        "report_type_label": rt_meta["label"],
        "organization": organization,
        "workspace_name": project.workspace.name if project.workspace else "",
        "project_name": project.name,
        "reporting_period": (
            f"{filters.get('from', 'Start')} to {filters.get('to', 'End')}"
            if (filters.get("from") or filters.get("to"))
            else date_range_str
        ),
        "generated_at": generated_at,
        "summary_source": ai_status["provider"],
        "sections": selected_sections,
        "avg_cycle_hours": avg_cycle_hours,
        "dataset_info": {
            "name": dv.dataset.name if dv else "Unknown",
            "event_count": event_count,
            "case_count": len(cases_meta),
            "unique_activities": len(performance.get("activities", [])),
            "unique_resources": len(performance.get("resources", [])),
            "date_range": date_range_str,
            "error_count": issues_err,
            "warning_count": issues_warn,
            "sla_rule": sla_rule_str,
            "completion_rule": str(dv.completion_rule_json or "Case status / observed") if dv else "—",
        },
        "kpis": kpis,
        "graph": graph,
        "performance": performance,
        "bottlenecks": bottlenecks,
        "variants": variants,
        "case_rows": case_rows,
        "anomaly_run": anom_run,
        "rt_run": rt_run,
        "sla_run": sla_run,
        "sim_run": sim_run,
        "recommendations": recs,
    }

    if fmt == "csv":
        rows = [
            {
                "transition": sanitize_spreadsheet_cell(b["transition"]),
                "occurrences": b["occurrences"],
                "affected_cases": b["affected_cases"],
                "median_gap_hours": round(b["median_gap_seconds"] / 3600.0, 2),
                "p90_gap_hours": round(b["p90_gap_seconds"] / 3600.0, 2),
                "excess_hours_total": round(b["estimated_excess_seconds_total"] / 3600.0, 2),
            }
            for b in bottlenecks.get("items", [])
        ]
        pd.DataFrame(rows).to_csv(path, index=False)
    elif fmt == "xlsx":
        build_excel_report(path, ctx)
    else:
        build_pdf_report(path, ctx)

    report = Report(
        id=report_id,
        project_id=project.id,
        analysis_run_id=analysis_run.id,
        dataset_version_id=analysis_run.dataset_version_id,
        created_by=created_by,
        report_type=report_type,
        title=report_title,
        storage_key=key,
        format=fmt,
        status="completed",
        metadata_json={
            "generator_version": "2.0.0-platypus",
            "organization": organization,
            "sections": selected_sections,
            "dataset_name": ctx["dataset_info"]["name"],
            "event_count": event_count,
            "case_count": len(cases_meta),
            "file_size_bytes": os.path.getsize(path),
        },
    )
    db.session.add(report)
    db.session.commit()
    return report


def delete_report_and_artifact(report: Report) -> None:
    """Delete report file and database record."""
    try:
        path = resolve_report_path(report.storage_key)
        if os.path.exists(path):
            os.remove(path)
    except (ValueError, OSError):
        pass
    db.session.delete(report)
    db.session.commit()
