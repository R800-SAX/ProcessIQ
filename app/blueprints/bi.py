from flask import Blueprint, abort, render_template
from flask_login import login_required

from app.extensions import db
from app.models.bi import (
    BIDashboard,
    BIDataset,
    BIMeasure,
    BISavedQuery,
    BISemanticModel,
)
from app.models.core import Project
from app.models.ingestion import Dataset, DatasetVersion
from app.services.authorization import has_workspace_role

bi_bp = Blueprint("bi", __name__)


def _auth_project(pid: str, min_role: str = "viewer") -> Project:
    project = db.session.get(Project, pid)
    if not project:
        abort(404)
    if not has_workspace_role(project.workspace_id, min_role):
        abort(403)
    return project


@bi_bp.get("/projects/<pid>/bi")
@login_required
def bi_studio_page(pid: str):
    project = _auth_project(pid, "viewer")
    bi_datasets = BIDataset.query.filter_by(project_id=pid).order_by(BIDataset.created_at.desc()).all()
    process_dvs = (
        DatasetVersion.query.join(Dataset)
        .filter(Dataset.project_id == pid, DatasetVersion.status == "committed")
        .all()
    )
    measures = BIMeasure.query.filter_by(project_id=pid).order_by(BIMeasure.created_at.desc()).all()
    dashboards = BIDashboard.query.filter_by(project_id=pid).order_by(BIDashboard.updated_at.desc()).all()
    queries = BISavedQuery.query.filter_by(project_id=pid).order_by(BISavedQuery.created_at.desc()).all()
    models = BISemanticModel.query.filter_by(project_id=pid).all()
    return render_template(
        "bi/studio.html",
        project=project,
        bi_datasets=bi_datasets,
        process_dvs=process_dvs,
        measures=measures,
        dashboards=dashboards,
        saved_queries=queries,
        semantic_models=models,
    )


@bi_bp.get("/projects/<pid>/bi/published/<did>")
@login_required
def bi_published_viewer(pid: str, did: str):
    project = _auth_project(pid, "viewer")
    dash = db.session.get(BIDashboard, did)
    if not dash or dash.project_id != project.id or not dash.is_published:
        abort(404)
    return render_template("bi/published.html", project=project, dashboard=dash)
