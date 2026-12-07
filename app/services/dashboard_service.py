from app.models.analytics import AnalysisRun
from app.models.core import AuditLog, Membership, Project
from app.models.ingestion import Dataset, DatasetVersion
from app.models.modules import Report
from app.services.analysis import get_analysis_payload

ACTION_LABELS = {
    "workspace.create": "Workspace created",
    "workspace.update": "Workspace renamed",
    "project.create": "Project created",
    "project.update": "Project updated",
    "project.delete": "Project deleted",
    "member.add": "Member added",
    "member.update": "Member role updated",
    "member.remove": "Member removed",
    "dataset.upload": "Dataset uploaded",
    "dataset.commit": "Dataset committed",
    "dataset.load_demo": "Demo dataset loaded",
    "dataset.delete": "Dataset deleted",
    "analysis.run": "Analysis saved",
    "model.train": "ML model trained",
    "simulation.run": "Simulation completed",
    "report.generate": "Report generated",
    "report.delete": "Report deleted",
}


def build_user_dashboard_context(user_id: str) -> dict:
    """Aggregate real workspace, project, dataset, analytics, activity, and report metrics."""
    memberships = Membership.query.filter_by(user_id=user_id).all()
    ws_ids = [m.workspace_id for m in memberships]

    if not ws_ids:
        return {
            "kpis": {
                "total_workspaces": 0,
                "total_projects": 0,
                "committed_datasets": 0,
                "total_events": 0,
                "saved_analyses": 0,
                "generated_reports": 0,
            },
            "workspaces": [],
            "recent_projects": [],
            "latest_analytics": None,
            "recent_activity": [],
            "recent_reports": [],
            "all_datasets": [],
        }

    projects = (
        Project.query.filter(Project.workspace_id.in_(ws_ids))
        .order_by(Project.created_at.desc())
        .all()
    )
    proj_ids = [p.id for p in projects]
    proj_map = {p.id: p for p in projects}

    committed_versions = (
        DatasetVersion.query.join(Dataset)
        .filter(Dataset.project_id.in_(proj_ids), DatasetVersion.status == "committed")
        .order_by(DatasetVersion.created_at.desc())
        .all()
        if proj_ids
        else []
    )
    analyses = (
        AnalysisRun.query.filter(
            AnalysisRun.project_id.in_(proj_ids), AnalysisRun.status == "completed"
        )
        .order_by(AnalysisRun.created_at.desc())
        .all()
        if proj_ids
        else []
    )
    reports = (
        Report.query.filter(Report.project_id.in_(proj_ids))
        .order_by(Report.created_at.desc())
        .all()
        if proj_ids
        else []
    )

    total_events = sum(dv.row_count for dv in committed_versions)

    # Workspace cards
    workspace_cards = []
    for m in memberships:
        ws = m.workspace
        ws_projs = [p for p in projects if p.workspace_id == ws.id]
        ws_proj_ids = {p.id for p in ws_projs}
        ws_dvs = [dv for dv in committed_versions if dv.dataset.project_id in ws_proj_ids]
        last_dt = max(
            [ws.created_at] + [p.created_at for p in ws_projs] + [dv.created_at for dv in ws_dvs]
        )
        workspace_cards.append(
            {
                "workspace": ws,
                "role": m.role,
                "project_count": len(ws_projs),
                "dataset_count": len(ws_dvs),
                "recent_projects": ws_projs[:3],
                "last_updated": last_dt.strftime("%Y-%m-%d"),
            }
        )

    # Recent projects
    recent_projects = []
    for p in projects[:10]:
        p_dvs = [dv for dv in committed_versions if dv.dataset.project_id == p.id]
        p_ev_count = sum(dv.row_count for dv in p_dvs)
        p_runs = [a for a in analyses if a.project_id == p.id]
        last_dt = max(
            [p.created_at]
            + [dv.created_at for dv in p_dvs]
            + [a.created_at for a in p_runs]
        )
        recent_projects.append(
            {
                "project": p,
                "workspace_name": p.workspace.name,
                "dataset_count": len(p_dvs),
                "event_count": p_ev_count,
                "analysis_status": "Analyzed" if p_runs else ("Ready" if p_dvs else "No Data"),
                "latest_analysis_id": p_runs[0].id if p_runs else None,
                "last_updated": last_dt.strftime("%Y-%m-%d"),
            }
        )

    # Latest Analytics Overview (strictly single project + single dataset_version, never mixed)
    latest_analytics = None
    if analyses:
        top_run = analyses[0]
        top_proj = proj_map.get(top_run.project_id)
        top_dv = next(
            (dv for dv in committed_versions if dv.id == top_run.dataset_version_id), None
        )
        kpis_payload = get_analysis_payload(top_run.id, "kpis") or {}
        bn_payload = get_analysis_payload(top_run.id, "bottlenecks") or {}
        perf_payload = get_analysis_payload(top_run.id, "performance") or {}
        top_bn = bn_payload.get("items", [{}])[0].get("transition") if bn_payload.get("items") else None
        latest_analytics = {
            "analysis_run": top_run,
            "project": top_proj,
            "dataset_name": top_dv.dataset.name if top_dv else "Dataset",
            "event_count": top_dv.row_count if top_dv else 0,
            "sla_label": (
                f"{top_proj.sla_seconds / 3600:.1f}h"
                if (top_proj and top_proj.sla_seconds)
                else ("Per-case sla_hours" if kpis_payload.get("sla_breach_rate") is not None else "Not configured")
            ),
            "kpis": kpis_payload,
            "top_bottleneck": top_bn or "None identified",
            "activities": (perf_payload.get("activities") or [])[:8],
        }

    # Activity feed from AuditLog
    audit_rows = (
        AuditLog.query.filter(AuditLog.workspace_id.in_(ws_ids))
        .order_by(AuditLog.created_at.desc())
        .limit(12)
        .all()
    )
    recent_activity = [
        {
            "action": row.action,
            "label": ACTION_LABELS.get(row.action, row.action),
            "target_type": row.target_type,
            "target_id": row.target_id,
            "workspace_id": row.workspace_id,
            "created_at": row.created_at.strftime("%Y-%m-%d %H:%M"),
        }
        for row in audit_rows
    ]

    # Report Centre
    recent_reports = []
    for rep in reports[:8]:
        p = proj_map.get(rep.project_id)
        recent_reports.append(
            {
                "id": rep.id,
                "title": rep.title,
                "project_id": rep.project_id,
                "project_name": p.name if p else "Project",
                "dataset_name": (rep.metadata_json or {}).get("dataset_name", "—"),
                "format": rep.format,
                "created_at": rep.created_at.strftime("%Y-%m-%d %H:%M"),
            }
        )

    return {
        "kpis": {
            "total_workspaces": len(memberships),
            "total_projects": len(projects),
            "committed_datasets": len(committed_versions),
            "total_events": total_events,
            "saved_analyses": len(analyses),
            "generated_reports": len(reports),
        },
        "workspaces": workspace_cards,
        "recent_projects": recent_projects,
        "latest_analytics": latest_analytics,
        "recent_activity": recent_activity,
        "recent_reports": recent_reports,
        "all_datasets": committed_versions,
    }
