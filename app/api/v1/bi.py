import io
import os
import secrets

import duckdb
from flask import Blueprint, g, jsonify, request, send_file
from flask_login import current_user
from pydantic import BaseModel, Field, ValidationError

from app.extensions import db
from app.models.bi import (
    BIChart,
    BIDashboard,
    BIDashboardPage,
    BIDashboardVersion,
    BIDataset,
    BIMeasure,
    BIRelationship,
    BISavedQuery,
    BISemanticModel,
    BITransformationPipeline,
    BIWidget,
)
from app.models.ingestion import DatasetVersion
from app.services.analysis import load_case_events_for_version
from app.services.authorization import record_audit, require_project_role
from app.services.bi_ai import (
    generate_chart_config_from_prompt,
    generate_dashboard_layout_from_prompt,
)
from app.services.bi_export import export_bi_dashboard
from engines.bi.advanced_analytics import run_advanced_analytics
from engines.bi.chart_query import recommend_charts, run_chart_query
from engines.bi.connectors import (
    detect_schema,
    fetch_database_df,
    fetch_rest_api_df,
    load_bi_dataframe,
    read_bi_file_to_df,
    resolve_bi_path,
    save_bi_dataframe,
)
from engines.bi.iq_expressions import validate_expression
from engines.bi.semantic_model import validate_relationship
from engines.bi.sql_studio import execute_isolated_sql
from engines.bi.transforms import apply_transformation_steps

bi_api_bp = Blueprint("bi_api", __name__, url_prefix="/bi")


def _err(code: str, msg: str, status: int, details: dict | None = None):
    return (
        jsonify(
            {
                "error": {"code": code, "message": msg, "details": details or {}},
                "request_id": getattr(g, "request_id", None),
            }
        ),
        status,
    )


def _active_df_for_dataset(ds: BIDataset):
    pipe = BITransformationPipeline.query.filter_by(bi_dataset_id=ds.id).first()
    key = pipe.transformed_storage_key if (pipe and pipe.transformed_storage_key) else ds.storage_key
    return load_bi_dataframe(key)


# --- 1. Data Import & Management ---


@bi_api_bp.post("/projects/<pid>/datasets/import")
def import_bi_dataset(pid: str):
    project, err = require_project_role(pid, min_role="analyst")
    if err:
        return jsonify(err[0]), err[1]

    if "file" in request.files:
        f = request.files["file"]
        name = (request.form.get("name") or f.filename or "BI Dataset").strip()
        try:
            df, src_type = read_bi_file_to_df(f)
        except ValueError as exc:
            return _err("VALIDATION_ERROR", str(exc), 422)
        src_cfg = {"filename": f.filename}
    else:
        body = request.get_json(silent=True) or {}
        src_type = (body.get("source_type") or "").lower()
        name = (body.get("name") or "Imported Dataset").strip()
        try:
            if src_type == "rest_api":
                df = fetch_rest_api_df(
                    body.get("url", ""),
                    headers=body.get("headers"),
                    data_path=body.get("data_path"),
                )
                src_cfg = {"url": body.get("url", ""), "data_path": body.get("data_path")}
            elif src_type in {"sqlite", "mysql", "postgresql"}:
                df = fetch_database_df(body.get("connection_string", ""), body.get("table_name", ""))
                # Never expose password in stored config
                src_cfg = {"table_name": body.get("table_name", ""), "engine": src_type}
            elif src_type == "process_log":
                dv_id = body.get("dataset_version_id")
                dv = db.session.get(DatasetVersion, dv_id)
                if not dv or dv.dataset.project_id != project.id:
                    return _err("NOT_FOUND", "Process dataset version not found.", 404)
                _, cases_events = load_case_events_for_version(dv.id)
                import pandas as pd

                rows = []
                for cid, evs in cases_events.items():
                    for ev in evs:
                        rows.append(
                            {
                                "case_id": cid,
                                "activity": ev["activity"],
                                "timestamp": ev["event_at"].isoformat(),
                                "resource": ev.get("resource"),
                                "cost": ev.get("cost"),
                            }
                        )
                df = pd.DataFrame(rows)
                src_cfg = {"dataset_version_id": dv.id}
            else:
                return _err("VALIDATION_ERROR", "Provide a file upload or valid source_type.", 422)
        except (ValueError, RuntimeError, OSError) as exc:
            return _err("CONNECTOR_ERROR", str(exc), 422)

    key = save_bi_dataframe(df)
    schema = detect_schema(df)
    ds = BIDataset(
        project_id=project.id,
        name=name,
        source_type=src_type,
        source_config_json=src_cfg,
        storage_key=key,
        schema_json=schema,
        row_count=len(df),
        column_count=len(df.columns),
        created_by=current_user.id if current_user.is_authenticated else None,
    )
    db.session.add(ds)
    db.session.flush()
    record_audit(project.workspace_id, "bi.dataset.import", "bi_dataset", ds.id)
    db.session.commit()

    return (
        jsonify(
            {
                "data": {
                    "id": ds.id,
                    "name": ds.name,
                    "source_type": ds.source_type,
                    "row_count": ds.row_count,
                    "column_count": ds.column_count,
                    "schema": ds.schema_json,
                },
                "meta": {},
            }
        ),
        201,
    )


@bi_api_bp.get("/projects/<pid>/datasets")
def list_bi_datasets(pid: str):
    _, err = require_project_role(pid, min_role="viewer")
    if err:
        return jsonify(err[0]), err[1]
    items = BIDataset.query.filter_by(project_id=pid).order_by(BIDataset.created_at.desc()).all()
    return (
        jsonify(
            {
                "data": [
                    {
                        "id": d.id,
                        "name": d.name,
                        "source_type": d.source_type,
                        "row_count": d.row_count,
                        "column_count": d.column_count,
                        "schema": d.schema_json,
                        "created_at": d.created_at.isoformat(),
                    }
                    for d in items
                ],
                "meta": {"count": len(items)},
            }
        ),
        200,
    )


@bi_api_bp.get("/datasets/<did>/schema")
def get_bi_schema(did: str):
    ds = db.session.get(BIDataset, did)
    if not ds:
        return _err("NOT_FOUND", "BI dataset not found.", 404)
    _, err = require_project_role(ds.project_id, min_role="viewer")
    if err:
        return jsonify(err[0]), err[1]
    return jsonify({"data": {"id": ds.id, "name": ds.name, "schema": ds.schema_json}, "meta": {}}), 200


@bi_api_bp.get("/datasets/<did>/preview")
def preview_bi_dataset(did: str):
    ds = db.session.get(BIDataset, did)
    if not ds:
        return _err("NOT_FOUND", "BI dataset not found.", 404)
    _, err = require_project_role(ds.project_id, min_role="viewer")
    if err:
        return jsonify(err[0]), err[1]
    page = request.args.get("page", default=1, type=int)
    per_page = min(request.args.get("per_page", default=50, type=int), 200)
    df = _active_df_for_dataset(ds)
    start = max((page - 1) * per_page, 0)
    slice_df = df.iloc[start : start + per_page].fillna("")
    return (
        jsonify(
            {
                "data": {
                    "columns": [str(c) for c in df.columns],
                    "rows": slice_df.to_dict(orient="records"),
                    "total_rows": len(df),
                },
                "meta": {"page": page, "per_page": per_page},
            }
        ),
        200,
    )


@bi_api_bp.post("/datasets/<did>/refresh")
def refresh_bi_dataset(did: str):
    ds = db.session.get(BIDataset, did)
    if not ds:
        return _err("NOT_FOUND", "BI dataset not found.", 404)
    project, err = require_project_role(ds.project_id, min_role="analyst")
    if err:
        return jsonify(err[0]), err[1]

    df = load_bi_dataframe(ds.storage_key)
    pipe = BITransformationPipeline.query.filter_by(bi_dataset_id=ds.id).first()
    if pipe and pipe.steps_json:
        df_t = apply_transformation_steps(df, pipe.steps_json)
        pipe.transformed_storage_key = save_bi_dataframe(df_t)
        ds.schema_json = detect_schema(df_t)
        ds.row_count = len(df_t)
        ds.column_count = len(df_t.columns)
    record_audit(project.workspace_id, "bi.dataset.refresh", "bi_dataset", ds.id)
    db.session.commit()
    return jsonify({"data": {"id": ds.id, "row_count": ds.row_count, "schema": ds.schema_json}, "meta": {}}), 200


@bi_api_bp.delete("/datasets/<did>")
def delete_bi_dataset(did: str):
    ds = db.session.get(BIDataset, did)
    if not ds:
        return _err("NOT_FOUND", "BI dataset not found.", 404)
    project, err = require_project_role(ds.project_id, min_role="admin")
    if err:
        return jsonify(err[0]), err[1]

    for key in [ds.storage_key] + [p.transformed_storage_key for p in ds.pipelines]:
        if key:
            try:
                p = resolve_bi_path(key)
                if os.path.exists(p):
                    os.remove(p)
            except (ValueError, OSError):
                pass
    db.session.delete(ds)
    record_audit(project.workspace_id, "bi.dataset.delete", "bi_dataset", did)
    db.session.commit()
    return jsonify({"data": {"deleted": did}, "meta": {}}), 200


# --- 2. Power Query Transformations ---


@bi_api_bp.post("/transformations/preview")
def preview_transformations():
    body = request.get_json(silent=True) or {}
    did = body.get("bi_dataset_id")
    steps = body.get("steps") or []
    ds = db.session.get(BIDataset, did)
    if not ds:
        return _err("NOT_FOUND", "BI dataset not found.", 404)
    _, err = require_project_role(ds.project_id, min_role="analyst")
    if err:
        return jsonify(err[0]), err[1]

    df = load_bi_dataframe(ds.storage_key)
    try:
        transformed = apply_transformation_steps(df, steps)
    except (ValueError, KeyError, TypeError) as exc:
        return _err("TRANSFORMATION_ERROR", str(exc), 422)
    return (
        jsonify(
            {
                "data": {
                    "columns": [str(c) for c in transformed.columns],
                    "rows": transformed.head(50).fillna("").to_dict(orient="records"),
                    "row_count": len(transformed),
                    "schema": detect_schema(transformed),
                },
                "meta": {},
            }
        ),
        200,
    )


@bi_api_bp.post("/transformations/apply")
def apply_transformations():
    body = request.get_json(silent=True) or {}
    did = body.get("bi_dataset_id")
    steps = body.get("steps") or []
    ds = db.session.get(BIDataset, did)
    if not ds:
        return _err("NOT_FOUND", "BI dataset not found.", 404)
    project, err = require_project_role(ds.project_id, min_role="analyst")
    if err:
        return jsonify(err[0]), err[1]

    df = load_bi_dataframe(ds.storage_key)
    try:
        transformed = apply_transformation_steps(df, steps)
    except (ValueError, KeyError, TypeError) as exc:
        return _err("TRANSFORMATION_ERROR", str(exc), 422)

    pipe = BITransformationPipeline.query.filter_by(bi_dataset_id=ds.id).first()
    if not pipe:
        pipe = BITransformationPipeline(bi_dataset_id=ds.id)
        db.session.add(pipe)
    pipe.steps_json = steps
    pipe.transformed_storage_key = save_bi_dataframe(transformed)
    ds.schema_json = detect_schema(transformed)
    ds.row_count = len(transformed)
    ds.column_count = len(transformed.columns)
    record_audit(project.workspace_id, "bi.transform.apply", "bi_dataset", ds.id)
    db.session.commit()

    return jsonify({"data": {"id": ds.id, "row_count": ds.row_count, "schema": ds.schema_json, "steps": steps}, "meta": {}}), 200


@bi_api_bp.get("/datasets/<did>/transformations")
def get_transformations(did: str):
    ds = db.session.get(BIDataset, did)
    if not ds:
        return _err("NOT_FOUND", "BI dataset not found.", 404)
    _, err = require_project_role(ds.project_id, min_role="viewer")
    if err:
        return jsonify(err[0]), err[1]
    pipe = BITransformationPipeline.query.filter_by(bi_dataset_id=ds.id).first()
    return jsonify({"data": {"steps": pipe.steps_json if pipe else []}, "meta": {}}), 200


# --- 3. Semantic Data Modelling ---


@bi_api_bp.post("/projects/<pid>/models")
def create_semantic_model(pid: str):
    project, err = require_project_role(pid, min_role="analyst")
    if err:
        return jsonify(err[0]), err[1]
    body = request.get_json(silent=True) or {}
    model = BISemanticModel(
        project_id=project.id,
        name=(body.get("name") or "BI Semantic Model").strip(),
        tables_json=body.get("tables") or [],
        layout_json=body.get("layout") or {},
    )
    db.session.add(model)
    db.session.commit()
    return jsonify({"data": {"id": model.id, "name": model.name, "tables": model.tables_json}, "meta": {}}), 201


@bi_api_bp.get("/models/<mid>")
def get_semantic_model(mid: str):
    model = db.session.get(BISemanticModel, mid)
    if not model:
        return _err("NOT_FOUND", "Semantic model not found.", 404)
    _, err = require_project_role(model.project_id, min_role="viewer")
    if err:
        return jsonify(err[0]), err[1]
    return (
        jsonify(
            {
                "data": {
                    "id": model.id,
                    "name": model.name,
                    "tables": model.tables_json,
                    "relationships": [
                        {
                            "id": r.id,
                            "from_table_id": r.from_table_id,
                            "from_column": r.from_column,
                            "to_table_id": r.to_table_id,
                            "to_column": r.to_column,
                            "cardinality": r.cardinality,
                            "cross_filter_direction": r.cross_filter_direction,
                            "validation": r.validation_json,
                        }
                        for r in model.relationships
                    ],
                },
                "meta": {},
            }
        ),
        200,
    )


@bi_api_bp.post("/models/<mid>/relationships")
def add_relationship(mid: str):
    model = db.session.get(BISemanticModel, mid)
    if not model:
        return _err("NOT_FOUND", "Semantic model not found.", 404)
    _, err = require_project_role(model.project_id, min_role="analyst")
    if err:
        return jsonify(err[0]), err[1]

    body = request.get_json(silent=True) or {}
    from_ds = db.session.get(BIDataset, body.get("from_table_id"))
    to_ds = db.session.get(BIDataset, body.get("to_table_id"))
    if not from_ds or not to_ds or from_ds.project_id != model.project_id or to_ds.project_id != model.project_id:
        return _err("NOT_FOUND", "Both tables must belong to this project.", 404)

    from_df = _active_df_for_dataset(from_ds)
    to_df = _active_df_for_dataset(to_ds)
    existing_edges = [(r.from_table_id, r.to_table_id) for r in model.relationships]
    val = validate_relationship(
        from_df,
        body.get("from_column", ""),
        to_df,
        body.get("to_column", ""),
        cardinality=body.get("cardinality", "many_to_one"),
        existing_edges=existing_edges,
        from_id=from_ds.id,
        to_id=to_ds.id,
    )
    if not val["valid"]:
        return _err("RELATIONSHIP_INVALID", val["error"], 422, details=val)

    rel = BIRelationship(
        model_id=model.id,
        from_table_id=from_ds.id,
        from_column=body.get("from_column"),
        to_table_id=to_ds.id,
        to_column=body.get("to_column"),
        cardinality=body.get("cardinality", "many_to_one"),
        cross_filter_direction=body.get("cross_filter_direction", "single"),
        validation_json=val,
    )
    db.session.add(rel)
    db.session.commit()
    return jsonify({"data": {"id": rel.id, "validation": val}, "meta": {}}), 201


@bi_api_bp.delete("/relationships/<rid>")
def delete_relationship(rid: str):
    rel = db.session.get(BIRelationship, rid)
    if not rel:
        return _err("NOT_FOUND", "Relationship not found.", 404)
    _, err = require_project_role(rel.model.project_id, min_role="analyst")
    if err:
        return jsonify(err[0]), err[1]
    db.session.delete(rel)
    db.session.commit()
    return jsonify({"data": {"deleted": rid}, "meta": {}}), 200


# --- 4. IQ Expressions (Measures) ---


@bi_api_bp.post("/measures/validate")
def validate_bi_measure():
    body = request.get_json(silent=True) or {}
    did = body.get("bi_dataset_id")
    cols = None
    if did:
        ds = db.session.get(BIDataset, did)
        if ds:
            _, err = require_project_role(ds.project_id, min_role="viewer")
            if err:
                return jsonify(err[0]), err[1]
            cols = [c["name"] for c in ds.schema_json]
    res = validate_expression(body.get("expression", ""), cols)
    return jsonify({"data": res, "meta": {}}), 200 if res["valid"] else 422


@bi_api_bp.post("/projects/<pid>/measures")
def create_bi_measure(pid: str):
    project, err = require_project_role(pid, min_role="analyst")
    if err:
        return jsonify(err[0]), err[1]
    body = request.get_json(silent=True) or {}
    ds = db.session.get(BIDataset, body.get("bi_dataset_id"))
    if not ds or ds.project_id != project.id:
        return _err("NOT_FOUND", "BI dataset not found.", 404)

    cols = [c["name"] for c in ds.schema_json]
    val = validate_expression(body.get("expression", ""), cols)
    if not val["valid"]:
        return _err("EXPRESSION_INVALID", val["error"], 422)

    m = BIMeasure(
        project_id=project.id,
        bi_dataset_id=ds.id,
        name=(body.get("name") or "New Measure").strip(),
        kind=body.get("kind", "measure"),
        expression=body.get("expression", ""),
        format_str=body.get("format_str", "#,##0.00"),
    )
    db.session.add(m)
    db.session.commit()
    return jsonify({"data": {"id": m.id, "name": m.name, "expression": m.expression, "kind": m.kind}, "meta": {}}), 201


@bi_api_bp.get("/projects/<pid>/measures")
def list_bi_measures(pid: str):
    _, err = require_project_role(pid, min_role="viewer")
    if err:
        return jsonify(err[0]), err[1]
    items = BIMeasure.query.filter_by(project_id=pid).order_by(BIMeasure.created_at.desc()).all()
    return (
        jsonify(
            {
                "data": [
                    {"id": m.id, "bi_dataset_id": m.bi_dataset_id, "name": m.name, "kind": m.kind, "expression": m.expression}
                    for m in items
                ],
                "meta": {"count": len(items)},
            }
        ),
        200,
    )


@bi_api_bp.delete("/measures/<mid>")
def delete_bi_measure(mid: str):
    m = db.session.get(BIMeasure, mid)
    if not m:
        return _err("NOT_FOUND", "Measure not found.", 404)
    _, err = require_project_role(m.project_id, min_role="analyst")
    if err:
        return jsonify(err[0]), err[1]
    db.session.delete(m)
    db.session.commit()
    return jsonify({"data": {"deleted": mid}, "meta": {}}), 200


# --- 5. Visualizations & Chart Query ---


@bi_api_bp.post("/charts/query")
def query_bi_chart():
    body = request.get_json(silent=True) or {}
    ds = db.session.get(BIDataset, body.get("bi_dataset_id"))
    if not ds:
        return _err("NOT_FOUND", "BI dataset not found.", 404)
    _, err = require_project_role(ds.project_id, min_role="viewer")
    if err:
        return jsonify(err[0]), err[1]

    df = _active_df_for_dataset(ds)
    measures = {m.name: m.expression for m in ds.measures}
    try:
        res = run_chart_query(df, body.get("config") or body, filters=body.get("filters"), measures_map=measures)
    except ValueError as exc:
        return _err("QUERY_ERROR", str(exc), 422)
    return jsonify({"data": res, "meta": {}}), 200


@bi_api_bp.get("/datasets/<did>/recommendations")
def chart_recommendations(did: str):
    ds = db.session.get(BIDataset, did)
    if not ds:
        return _err("NOT_FOUND", "BI dataset not found.", 404)
    _, err = require_project_role(ds.project_id, min_role="viewer")
    if err:
        return jsonify(err[0]), err[1]
    return jsonify({"data": recommend_charts(ds.schema_json), "meta": {}}), 200


@bi_api_bp.post("/projects/<pid>/charts")
def save_bi_chart(pid: str):
    project, err = require_project_role(pid, min_role="analyst")
    if err:
        return jsonify(err[0]), err[1]
    body = request.get_json(silent=True) or {}
    ds = db.session.get(BIDataset, body.get("bi_dataset_id"))
    if not ds or ds.project_id != project.id:
        return _err("NOT_FOUND", "BI dataset not found.", 404)
    c = BIChart(
        project_id=project.id,
        bi_dataset_id=ds.id,
        title=(body.get("title") or "Saved Chart").strip(),
        chart_type=body.get("chart_type", "column"),
        config_json=body.get("config") or {},
        created_by=current_user.id if current_user.is_authenticated else None,
    )
    db.session.add(c)
    db.session.commit()
    return jsonify({"data": {"id": c.id, "title": c.title, "chart_type": c.chart_type}, "meta": {}}), 201


# --- 6. Dashboards, Publishing, Querying & Exporting ---


class DashboardCreatePayload(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    description: str | None = None
    pages: list[dict] | None = None


@bi_api_bp.post("/projects/<pid>/dashboards")
def create_bi_dashboard(pid: str):
    project, err = require_project_role(pid, min_role="analyst")
    if err:
        return jsonify(err[0]), err[1]
    try:
        payload = DashboardCreatePayload.model_validate(request.get_json(silent=True) or {})
    except ValidationError as exc:
        return _err("VALIDATION_ERROR", "Invalid dashboard payload.", 422, {"errors": exc.errors()})

    dash = BIDashboard(
        project_id=project.id,
        title=payload.title.strip(),
        description=payload.description,
        created_by=current_user.id if current_user.is_authenticated else None,
    )
    db.session.add(dash)
    db.session.flush()

    pages_data = payload.pages or [{"title": "Overview", "widgets": []}]
    for idx, p in enumerate(pages_data):
        page = BIDashboardPage(dashboard_id=dash.id, title=p.get("title", f"Page {idx + 1}"), order_index=idx)
        db.session.add(page)
        db.session.flush()
        for w in p.get("widgets", []):
            db.session.add(
                BIWidget(
                    page_id=page.id,
                    widget_type=w.get("widget_type", "chart"),
                    title=w.get("title", "Widget"),
                    layout_json=w.get("layout", {"x": 0, "y": 0, "w": 6, "h": 4}),
                    config_json=w.get("config", {}),
                )
            )

    record_audit(project.workspace_id, "bi.dashboard.create", "bi_dashboard", dash.id)
    db.session.commit()
    return jsonify({"data": {"id": dash.id, "title": dash.title}, "meta": {}}), 201


@bi_api_bp.get("/projects/<pid>/dashboards")
def list_bi_dashboards(pid: str):
    _, err = require_project_role(pid, min_role="viewer")
    if err:
        return jsonify(err[0]), err[1]
    items = BIDashboard.query.filter_by(project_id=pid).order_by(BIDashboard.updated_at.desc()).all()
    return (
        jsonify(
            {
                "data": [
                    {
                        "id": d.id,
                        "title": d.title,
                        "is_published": d.is_published,
                        "version": d.version,
                        "pages_count": len(d.pages),
                        "updated_at": d.updated_at.isoformat(),
                    }
                    for d in items
                ],
                "meta": {"count": len(items)},
            }
        ),
        200,
    )


def _serialize_dashboard(dash: BIDashboard) -> dict:
    return {
        "id": dash.id,
        "project_id": dash.project_id,
        "title": dash.title,
        "description": dash.description,
        "is_published": dash.is_published,
        "sharing_scope": dash.sharing_scope,
        "version": dash.version,
        "filters": dash.filters_json,
        "pages": [
            {
                "id": p.id,
                "title": p.title,
                "order_index": p.order_index,
                "widgets": [
                    {
                        "id": w.id,
                        "widget_type": w.widget_type,
                        "title": w.title,
                        "layout": w.layout_json,
                        "config": w.config_json,
                    }
                    for w in p.widgets
                ],
            }
            for p in dash.pages
        ],
    }


@bi_api_bp.get("/dashboards/<did>")
def get_bi_dashboard(did: str):
    dash = db.session.get(BIDashboard, did)
    if not dash:
        return _err("NOT_FOUND", "Dashboard not found.", 404)
    _, err = require_project_role(dash.project_id, min_role="viewer")
    if err:
        return jsonify(err[0]), err[1]
    return jsonify({"data": _serialize_dashboard(dash), "meta": {}}), 200


@bi_api_bp.patch("/dashboards/<did>")
def update_bi_dashboard(did: str):
    dash = db.session.get(BIDashboard, did)
    if not dash:
        return _err("NOT_FOUND", "Dashboard not found.", 404)
    _, err = require_project_role(dash.project_id, min_role="analyst")
    if err:
        return jsonify(err[0]), err[1]

    body = request.get_json(silent=True) or {}
    if body.get("title"):
        dash.title = body["title"].strip()
    if "filters" in body:
        dash.filters_json = body["filters"]
    if "pages" in body and isinstance(body["pages"], list):
        for old_p in list(dash.pages):
            db.session.delete(old_p)
        db.session.flush()
        for idx, p in enumerate(body["pages"]):
            page = BIDashboardPage(dashboard_id=dash.id, title=p.get("title", f"Page {idx + 1}"), order_index=idx)
            db.session.add(page)
            db.session.flush()
            for w in p.get("widgets", []):
                db.session.add(
                    BIWidget(
                        page_id=page.id,
                        widget_type=w.get("widget_type", "chart"),
                        title=w.get("title", "Widget"),
                        layout_json=w.get("layout", {"x": 0, "y": 0, "w": 6, "h": 4}),
                        config_json=w.get("config", {}),
                    )
                )
    db.session.commit()
    return jsonify({"data": _serialize_dashboard(dash), "meta": {}}), 200


@bi_api_bp.delete("/dashboards/<did>")
def delete_bi_dashboard(did: str):
    dash = db.session.get(BIDashboard, did)
    if not dash:
        return _err("NOT_FOUND", "Dashboard not found.", 404)
    _, err = require_project_role(dash.project_id, min_role="admin")
    if err:
        return jsonify(err[0]), err[1]
    db.session.delete(dash)
    db.session.commit()
    return jsonify({"data": {"deleted": did}, "meta": {}}), 200


@bi_api_bp.post("/dashboards/<did>/publish")
def publish_bi_dashboard(did: str):
    dash = db.session.get(BIDashboard, did)
    if not dash:
        return _err("NOT_FOUND", "Dashboard not found.", 404)
    project, err = require_project_role(dash.project_id, min_role="analyst")
    if err:
        return jsonify(err[0]), err[1]

    body = request.get_json(silent=True) or {}
    revoke = bool(body.get("revoke", False))
    if revoke:
        dash.is_published = False
        dash.share_token = None
    else:
        dash.is_published = True
        dash.version += 1
        dash.sharing_scope = body.get("sharing_scope", "workspace")
        if not dash.share_token:
            dash.share_token = secrets.token_urlsafe(24)
        db.session.add(
            BIDashboardVersion(
                dashboard_id=dash.id,
                version=dash.version,
                snapshot_json=_serialize_dashboard(dash),
                published_by=current_user.id if current_user.is_authenticated else None,
            )
        )
    record_audit(project.workspace_id, "bi.dashboard.publish", "bi_dashboard", dash.id)
    db.session.commit()
    return (
        jsonify(
            {
                "data": {
                    "id": dash.id,
                    "is_published": dash.is_published,
                    "version": dash.version,
                    "view_url": f"/projects/{dash.project_id}/bi/published/{dash.id}" if dash.is_published else None,
                },
                "meta": {},
            }
        ),
        200,
    )


@bi_api_bp.post("/dashboards/<did>/query")
def query_bi_dashboard(did: str):
    dash = db.session.get(BIDashboard, did)
    if not dash:
        return _err("NOT_FOUND", "Dashboard not found.", 404)
    _, err = require_project_role(dash.project_id, min_role="viewer")
    if err:
        return jsonify(err[0]), err[1]

    body = request.get_json(silent=True) or {}
    filters = body.get("filters") or dash.filters_json or []
    ds_map = {d.id: d for d in BIDataset.query.filter_by(project_id=dash.project_id).all()}
    df_cache = {}
    results = {}

    for page in dash.pages:
        for w in page.widgets:
            cfg = w.config_json or {}
            ds_id = cfg.get("bi_dataset_id")
            if w.widget_type == "text":
                results[w.id] = {"text": cfg.get("text", "")}
                continue
            if ds_id and ds_id in ds_map:
                if ds_id not in df_cache:
                    df_cache[ds_id] = _active_df_for_dataset(ds_map[ds_id])
                measures = {m.name: m.expression for m in ds_map[ds_id].measures}
                try:
                    results[w.id] = run_chart_query(df_cache[ds_id], cfg, filters=filters, measures_map=measures)
                except ValueError as exc:
                    results[w.id] = {"error": str(exc)}
    return jsonify({"data": {"widgets": results}, "meta": {}}), 200


@bi_api_bp.post("/dashboards/<did>/export")
def export_dashboard_endpoint(did: str):
    dash = db.session.get(BIDashboard, did)
    if not dash:
        return _err("NOT_FOUND", "Dashboard not found.", 404)
    _, err = require_project_role(dash.project_id, min_role="viewer")
    if err:
        return jsonify(err[0]), err[1]

    body = request.get_json(silent=True) or {}
    fmt = body.get("format", "pdf")
    ds_map = {d.id: d for d in BIDataset.query.filter_by(project_id=dash.project_id).all()}
    path, dl_name = export_bi_dashboard(dash, fmt, ds_map, filters=body.get("filters"))
    with open(path, "rb") as f:
        buf = io.BytesIO(f.read())
    resp = send_file(buf, as_attachment=True, download_name=dl_name)
    resp.headers["Cache-Control"] = "no-store"
    return resp


# --- 7. SQL Studio, Advanced Analytics & AI ---


@bi_api_bp.post("/projects/<pid>/sql/execute")
def execute_bi_sql(pid: str):
    _, err = require_project_role(pid, min_role="analyst")
    if err:
        return jsonify(err[0]), err[1]
    body = request.get_json(silent=True) or {}
    ds_list = BIDataset.query.filter_by(project_id=pid).all()
    tables = {d.name: _active_df_for_dataset(d) for d in ds_list if d.storage_key}
    try:
        res = execute_isolated_sql(body.get("sql", ""), tables, max_rows=int(body.get("limit", 500)))
    except (ValueError, duckdb.Error) as exc:
        return _err("SQL_ERROR", str(exc), 422)
    return jsonify({"data": res, "meta": {}}), 200


@bi_api_bp.post("/projects/<pid>/sql/queries")
def save_bi_sql(pid: str):
    _, err = require_project_role(pid, min_role="analyst")
    if err:
        return jsonify(err[0]), err[1]
    body = request.get_json(silent=True) or {}
    q = BISavedQuery(
        project_id=pid,
        name=(body.get("name") or "Saved Query").strip(),
        sql_text=body.get("sql", ""),
        created_by=current_user.id if current_user.is_authenticated else None,
    )
    db.session.add(q)
    db.session.commit()
    return jsonify({"data": {"id": q.id, "name": q.name, "sql_text": q.sql_text}, "meta": {}}), 201


@bi_api_bp.post("/projects/<pid>/advanced-analytics")
def run_bi_advanced_analytics(pid: str):
    _, err = require_project_role(pid, min_role="viewer")
    if err:
        return jsonify(err[0]), err[1]
    body = request.get_json(silent=True) or {}
    ds = db.session.get(BIDataset, body.get("bi_dataset_id"))
    if not ds or ds.project_id != pid:
        return _err("NOT_FOUND", "BI dataset not found.", 404)
    df = _active_df_for_dataset(ds)
    try:
        res = run_advanced_analytics(df, body)
    except ValueError as exc:
        return _err("ANALYTICS_ERROR", str(exc), 422)
    return jsonify({"data": res, "meta": {}}), 200


@bi_api_bp.post("/ai/generate-chart")
def bi_ai_generate_chart():
    body = request.get_json(silent=True) or {}
    ds = db.session.get(BIDataset, body.get("bi_dataset_id"))
    if not ds:
        return _err("NOT_FOUND", "BI dataset not found.", 404)
    _, err = require_project_role(ds.project_id, min_role="viewer")
    if err:
        return jsonify(err[0]), err[1]
    res = generate_chart_config_from_prompt(body.get("prompt", ""), ds.schema_json)
    return jsonify({"data": res, "meta": {}}), 200


@bi_api_bp.post("/ai/generate-dashboard")
def bi_ai_generate_dashboard():
    body = request.get_json(silent=True) or {}
    ds = db.session.get(BIDataset, body.get("bi_dataset_id"))
    if not ds:
        return _err("NOT_FOUND", "BI dataset not found.", 404)
    _, err = require_project_role(ds.project_id, min_role="viewer")
    if err:
        return jsonify(err[0]), err[1]
    res = generate_dashboard_layout_from_prompt(body.get("prompt", ""), ds.schema_json)
    return jsonify({"data": res, "meta": {}}), 200
