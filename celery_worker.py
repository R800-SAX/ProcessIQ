from app import create_app
from app.tasks.jobs import make_celery

flask_app = create_app()
celery = make_celery(flask_app)


@celery.task(name="processiq.run_analysis")
def run_analysis_task(
    project_id: str,
    dataset_version_id: str,
    filters: dict | None = None,
    sla_seconds: int | None = None,
    reference_workflow_id: str | None = None,
):
    from app.extensions import db
    from app.models.core import Project
    from app.models.ingestion import DatasetVersion
    from app.services.analysis import run_analysis_sync

    project = db.session.get(Project, project_id)
    dv = db.session.get(DatasetVersion, dataset_version_id)
    if not project or not dv:
        return {"status": "failed", "reason": "Project or dataset version not found."}
    run, job = run_analysis_sync(
        project=project,
        dataset_version=dv,
        filters=filters,
        sla_seconds=sla_seconds,
        reference_workflow_id=reference_workflow_id,
    )
    return {"analysis_run_id": run.id, "job_id": job.id, "status": job.status}
