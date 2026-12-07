import hashlib
import os
import re
import uuid
from datetime import UTC
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pandas as pd
from flask import current_app
from werkzeug.utils import secure_filename

from app.extensions import db
from app.models.ingestion import Case, Dataset, DatasetVersion, Event, ValidationIssue

ALLOWED_EXTENSIONS = {".csv", ".xlsx"}


def _safe_storage_path(filename: str) -> tuple[str, str]:
    """Generate a safe storage key and absolute path inside UPLOAD_DIR."""
    clean = secure_filename(filename) or "upload.csv"
    ext = os.path.splitext(clean)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError("Only .csv and .xlsx files are supported.")
    key = f"{uuid.uuid4().hex}{ext}"
    upload_dir = current_app.config.get("UPLOAD_DIR", "instance/uploads")
    if not os.path.isabs(upload_dir):
        upload_dir = os.path.join(os.getcwd(), upload_dir)
    os.makedirs(upload_dir, exist_ok=True)
    return key, os.path.join(upload_dir, key)


def resolve_storage_path(storage_key: str) -> str:
    """Resolve storage key safely without path traversal."""
    if not re.fullmatch(r"[a-f0-9]{32}\.(csv|xlsx)", storage_key):
        raise ValueError("Invalid storage key.")
    upload_dir = current_app.config.get("UPLOAD_DIR", "instance/uploads")
    if not os.path.isabs(upload_dir):
        upload_dir = os.path.join(os.getcwd(), upload_dir)
    return os.path.join(upload_dir, storage_key)


def read_dataframe_from_path(path: str, max_rows: int | None = None) -> pd.DataFrame:
    """Read CSV or XLSX into a pandas DataFrame safely."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".csv":
        return pd.read_csv(path, nrows=max_rows, dtype=str, keep_default_na=True)
    if ext == ".xlsx":
        df = pd.read_excel(path, engine="openpyxl", nrows=max_rows, dtype=str)
        return df
    raise ValueError("Unsupported file extension.")


def compute_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def save_uploaded_dataset(
    project_id: str,
    user_id: str | None,
    name: str,
    file_storage,
    is_synthetic: bool = False,
) -> DatasetVersion:
    """Persist an uploaded CSV/XLSX file and create Dataset + DatasetVersion."""
    filename = file_storage.filename or "dataset.csv"
    key, abs_path = _safe_storage_path(filename)
    file_storage.save(abs_path)

    max_mb = current_app.config.get("MAX_UPLOAD_MB", 25)
    size_bytes = os.path.getsize(abs_path)
    if size_bytes == 0:
        os.remove(abs_path)
        raise ValueError("Uploaded file is empty.")
    if size_bytes > max_mb * 1024 * 1024:
        os.remove(abs_path)
        raise ValueError(f"File exceeds {max_mb} MB limit.")

    max_rows = current_app.config.get("MAX_EVENT_ROWS", 250000)
    df = read_dataframe_from_path(abs_path, max_rows=max_rows + 1)
    if len(df) > max_rows:
        os.remove(abs_path)
        raise ValueError(f"File exceeds {max_rows} row limit.")

    checksum = compute_sha256(abs_path)
    dataset = Dataset(
        project_id=project_id,
        name=name.strip() or filename,
        is_synthetic=is_synthetic,
        created_by=user_id,
    )
    db.session.add(dataset)
    db.session.flush()

    default_mapping = _guess_mapping(list(df.columns))
    version = DatasetVersion(
        dataset_id=dataset.id,
        version=1,
        storage_key=key,
        original_filename=secure_filename(filename) or "dataset.csv",
        checksum=checksum,
        mapping_json=default_mapping,
        completion_rule_json={},
        row_count=len(df),
        status="uploaded",
    )
    db.session.add(version)
    db.session.commit()
    return version


def save_dataframe_dataset(
    project_id: str,
    user_id: str | None,
    name: str,
    df: pd.DataFrame,
    completion_rule: dict | None = None,
    is_synthetic: bool = True,
) -> DatasetVersion:
    """Save an in-memory DataFrame (e.g. demo dataset) as a DatasetVersion."""
    key, abs_path = _safe_storage_path("demo.csv")
    df.to_csv(abs_path, index=False)
    checksum = compute_sha256(abs_path)

    dataset = Dataset(
        project_id=project_id,
        name=name,
        is_synthetic=is_synthetic,
        created_by=user_id,
    )
    db.session.add(dataset)
    db.session.flush()

    mapping = _guess_mapping(list(df.columns))
    version = DatasetVersion(
        dataset_id=dataset.id,
        version=1,
        storage_key=key,
        original_filename=f"{secure_filename(name)}.csv",
        checksum=checksum,
        mapping_json=mapping,
        completion_rule_json=completion_rule or {},
        row_count=len(df),
        status="uploaded",
    )
    db.session.add(version)
    db.session.commit()
    return version


def _guess_mapping(columns: list[str]) -> dict:
    """Guess canonical column mappings from header names."""
    lower_map = {c.lower().strip(): c for c in columns}
    mapping: dict[str, str | None] = {
        "case_id": None,
        "activity": None,
        "timestamp": None,
        "resource": None,
        "department": None,
        "cost": None,
        "lifecycle": None,
        "case_status": None,
    }
    aliases = {
        "case_id": ["case_id", "case", "caseid", "order_id", "ticket_id", "id"],
        "activity": ["activity", "event", "step", "task", "action"],
        "timestamp": ["timestamp", "event_at", "time", "datetime", "date", "created_at"],
        "resource": ["resource", "user", "agent", "owner", "assignee"],
        "department": ["department", "dept", "team", "group"],
        "cost": ["cost", "amount", "fee"],
        "lifecycle": ["lifecycle", "transition"],
        "case_status": ["case_status", "final_status", "status"],
    }
    for canonical, candidates in aliases.items():
        for cand in candidates:
            if cand in lower_map:
                mapping[canonical] = lower_map[cand]
                break
    return mapping


def get_preview(version: DatasetVersion, page: int = 1, per_page: int = 50) -> dict:
    """Return paginated preview rows and columns for a DatasetVersion."""
    path = resolve_storage_path(version.storage_key)
    df = read_dataframe_from_path(path)
    total = len(df)
    start = max((page - 1) * per_page, 0)
    end = start + per_page
    slice_df = df.iloc[start:end].fillna("")
    return {
        "columns": [str(c) for c in df.columns],
        "rows": slice_df.to_dict(orient="records"),
        "total_rows": total,
        "page": page,
        "per_page": per_page,
    }


def validate_dataset_version(
    version: DatasetVersion,
    mapping: dict,
    timezone_name: str = "UTC",
    completion_rule: dict | None = None,
) -> dict:
    """Validate mapped columns, timestamps, required fields, duplicates, and costs."""
    try:
        tz = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError:
        tz = UTC

    path = resolve_storage_path(version.storage_key)
    df = read_dataframe_from_path(path)

    # Clear prior issues
    ValidationIssue.query.filter_by(dataset_version_id=version.id).delete()

    issues: list[ValidationIssue] = []
    for req in ("case_id", "activity", "timestamp"):
        col = mapping.get(req)
        if not col or col not in df.columns:
            issues.append(
                ValidationIssue(
                    dataset_version_id=version.id,
                    row_number=None,
                    severity="error",
                    code="MISSING_MAPPING",
                    message=f"Required column mapping '{req}' is missing or not in file.",
                )
            )

    if issues:
        db.session.add_all(issues)
        version.mapping_json = mapping
        version.completion_rule_json = completion_rule or {}
        version.status = "failed"
        db.session.commit()
        return _summarize_issues(issues, version)

    case_col = mapping["case_id"]
    act_col = mapping["activity"]
    ts_col = mapping["timestamp"]
    cost_col = mapping.get("cost") if mapping.get("cost") in df.columns else None

    seen_exact: set[tuple[str, str, str]] = set()
    tied_timestamps: set[tuple[str, str]] = set()
    seen_case_ts: set[tuple[str, str]] = set()

    for idx, row in df.iterrows():
        row_num = int(idx) + 2  # 1-based + header
        cid = str(row[case_col]).strip() if pd.notna(row[case_col]) else ""
        act = str(row[act_col]).strip() if pd.notna(row[act_col]) else ""
        ts_raw = str(row[ts_col]).strip() if pd.notna(row[ts_col]) else ""

        if not cid:
            issues.append(
                ValidationIssue(
                    dataset_version_id=version.id,
                    row_number=row_num,
                    severity="error",
                    code="MISSING_CASE_ID",
                    message="Missing case_id.",
                )
            )
        if not act:
            issues.append(
                ValidationIssue(
                    dataset_version_id=version.id,
                    row_number=row_num,
                    severity="error",
                    code="EMPTY_ACTIVITY",
                    message="Empty activity name.",
                )
            )

        parsed_ts = pd.to_datetime(ts_raw, errors="coerce") if ts_raw else pd.NaT
        if pd.isna(parsed_ts):
            issues.append(
                ValidationIssue(
                    dataset_version_id=version.id,
                    row_number=row_num,
                    severity="error",
                    code="MALFORMED_TIMESTAMP",
                    message=f"Invalid timestamp '{ts_raw}'.",
                )
            )
        else:
            if parsed_ts.tzinfo is None:
                _ = parsed_ts.tz_localize(tz)

        if cid and act and ts_raw:
            key = (cid, act, ts_raw)
            if key in seen_exact:
                issues.append(
                    ValidationIssue(
                        dataset_version_id=version.id,
                        row_number=row_num,
                        severity="warning",
                        code="DUPLICATE_EVENT",
                        message="Duplicate (case_id, activity, timestamp) row preserved.",
                    )
                )
            seen_exact.add(key)

        if cid and ts_raw:
            ct_key = (cid, ts_raw)
            if ct_key in seen_case_ts and ct_key not in tied_timestamps:
                tied_timestamps.add(ct_key)
                issues.append(
                    ValidationIssue(
                        dataset_version_id=version.id,
                        row_number=row_num,
                        severity="warning",
                        code="TIED_TIMESTAMP",
                        message="Tied timestamps in case; source row order will be preserved.",
                    )
                )
            seen_case_ts.add(ct_key)

        if cost_col and pd.notna(row[cost_col]) and str(row[cost_col]).strip() != "":
            try:
                val = float(row[cost_col])
                if val < 0:
                    issues.append(
                        ValidationIssue(
                            dataset_version_id=version.id,
                            row_number=row_num,
                            severity="warning",
                            code="NEGATIVE_COST",
                            message=f"Negative cost value ({val}).",
                        )
                    )
            except ValueError:
                issues.append(
                    ValidationIssue(
                        dataset_version_id=version.id,
                        row_number=row_num,
                        severity="error",
                        code="INVALID_COST",
                        message=f"Non-numeric cost '{row[cost_col]}'.",
                    )
                )

    # Cap stored issues at 500 to keep DB responsive
    db.session.add_all(issues[:500])
    error_count = sum(1 for i in issues if i.severity == "error")
    version.mapping_json = mapping
    version.completion_rule_json = completion_rule or {}
    version.status = "validated" if error_count == 0 else "failed"
    db.session.commit()
    return _summarize_issues(issues, version)


def _summarize_issues(issues: list[ValidationIssue], version: DatasetVersion) -> dict:
    errors = [i for i in issues if i.severity == "error"]
    warnings = [i for i in issues if i.severity == "warning"]
    return {
        "status": version.status,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "issues": [
            {
                "row_number": i.row_number,
                "severity": i.severity,
                "code": i.code,
                "message": i.message,
            }
            for i in issues[:100]
        ],
    }


def commit_dataset_version(
    version: DatasetVersion, timezone_name: str = "UTC"
) -> dict:
    """Materialize validated CSV/XLSX rows into Case and Event tables."""
    if version.status != "validated":
        raise ValueError("Dataset version must be validated with zero errors before commit.")

    try:
        tz = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError:
        tz = UTC

    # Clear any prior partial commit
    Case.query.filter_by(dataset_version_id=version.id).delete()

    path = resolve_storage_path(version.storage_key)
    df = read_dataframe_from_path(path)
    m = version.mapping_json
    rule = version.completion_rule_json or {}
    terminal_activities = set(rule.get("terminal_activities") or [])

    case_col = m["case_id"]
    act_col = m["activity"]
    ts_col = m["timestamp"]
    res_col = m.get("resource") if m.get("resource") in df.columns else None
    dept_col = m.get("department") if m.get("department") in df.columns else None
    cost_col = m.get("cost") if m.get("cost") in df.columns else None
    life_col = m.get("lifecycle") if m.get("lifecycle") in df.columns else None
    status_col = m.get("case_status") if m.get("case_status") in df.columns else None

    grouped_events: dict[str, list[dict]] = {}
    for idx, row in df.iterrows():
        cid = str(row[case_col]).strip()
        act = str(row[act_col]).strip()
        ts = pd.to_datetime(str(row[ts_col]).strip())
        if ts.tzinfo is None:
            ts = ts.tz_localize(tz)
        ts_utc = ts.tz_convert(UTC).to_pydatetime()

        cost_val = None
        if cost_col and pd.notna(row[cost_col]) and str(row[cost_col]).strip() != "":
            cost_val = float(row[cost_col])

        attrs = {}
        if dept_col and pd.notna(row[dept_col]):
            attrs["department"] = str(row[dept_col]).strip()
        if "priority" in df.columns and pd.notna(row["priority"]):
            attrs["priority"] = str(row["priority"]).strip()
        if "sla_hours" in df.columns and pd.notna(row["sla_hours"]):
            try:
                attrs["sla_hours"] = float(row["sla_hours"])
            except ValueError:
                pass

        grouped_events.setdefault(cid, []).append(
            {
                "activity": act,
                "event_at": ts_utc,
                "source_row": int(idx) + 1,
                "resource": str(row[res_col]).strip() if res_col and pd.notna(row[res_col]) else None,
                "lifecycle": str(row[life_col]).strip() if life_col and pd.notna(row[life_col]) else None,
                "cost": cost_val,
                "case_status": str(row[status_col]).strip().lower() if status_col and pd.notna(row[status_col]) else None,
                "attributes_json": attrs,
            }
        )

    case_objs = []
    event_objs = []
    for ext_cid, ev_list in grouped_events.items():
        ev_list.sort(key=lambda e: (e["event_at"], e["source_row"]))
        start_at = ev_list[0]["event_at"]
        end_at = ev_list[-1]["event_at"]

        completed = None
        if terminal_activities:
            completed = any(e["activity"] in terminal_activities for e in ev_list)
        elif status_col:
            statuses = [e["case_status"] for e in ev_list if e["case_status"]]
            if statuses:
                completed = statuses[-1] in {"completed", "closed", "done", "resolved"}

        case_attrs = {}
        for ev in ev_list:
            ev_attrs = ev.get("attributes_json") or {}
            if "priority" in ev_attrs:
                case_attrs["priority"] = ev_attrs["priority"]
            if "sla_hours" in ev_attrs:
                case_attrs["sla_hours"] = ev_attrs["sla_hours"]

        case_obj = Case(
            dataset_version_id=version.id,
            external_case_id=ext_cid,
            start_at=start_at,
            end_at=end_at,
            completed=completed,
            attributes_json=case_attrs,
        )
        case_objs.append(case_obj)
        db.session.add(case_obj)
        db.session.flush()

        for ev in ev_list:
            event_objs.append(
                Event(
                    dataset_version_id=version.id,
                    case_id=case_obj.id,
                    activity=ev["activity"],
                    event_at=ev["event_at"],
                    source_row=ev["source_row"],
                    resource=ev["resource"],
                    lifecycle=ev["lifecycle"],
                    cost=ev["cost"],
                    attributes_json=ev["attributes_json"],
                )
            )

    db.session.bulk_save_objects(event_objs)
    version.status = "committed"
    db.session.commit()
    return {
        "dataset_version_id": version.id,
        "cases_committed": len(case_objs),
        "events_committed": len(event_objs),
        "status": version.status,
    }


class DatasetHasDependenciesError(Exception):
    """Raised when deleting a dataset with dependent records without confirmation."""

    def __init__(self, dependencies: dict):
        self.dependencies = dependencies
        super().__init__("Dataset has dependent records requiring confirmation.")


def get_dataset_dependencies(dataset: Dataset) -> dict:
    """Return counts of all dependent records linked to this dataset's versions."""
    from app.models.analytics import AnalysisRun
    from app.models.ml import ModelRun
    from app.models.modules import Report, Scenario, SimulationRun

    dv_ids = [v.id for v in dataset.versions]
    if not dv_ids:
        return {
            "versions": 0,
            "cases": 0,
            "events": 0,
            "analyses": 0,
            "models": 0,
            "simulations": 0,
            "reports": 0,
            "has_dependencies": False,
        }

    cases_cnt = Case.query.filter(Case.dataset_version_id.in_(dv_ids)).count()
    events_cnt = Event.query.filter(Event.dataset_version_id.in_(dv_ids)).count()
    analyses = AnalysisRun.query.filter(AnalysisRun.dataset_version_id.in_(dv_ids)).all()
    ar_ids = [a.id for a in analyses]
    models_cnt = ModelRun.query.filter(ModelRun.dataset_version_id.in_(dv_ids)).count()
    sims_cnt = (
        SimulationRun.query.join(Scenario)
        .filter(Scenario.analysis_run_id.in_(ar_ids))
        .count()
        if ar_ids
        else 0
    )
    reports_q = Report.query.filter(
        db.or_(
            Report.dataset_version_id.in_(dv_ids),
            Report.analysis_run_id.in_(ar_ids) if ar_ids else False,
        )
    )
    reports_cnt = reports_q.count()

    has_deps = any([cases_cnt, len(analyses), models_cnt, sims_cnt, reports_cnt])
    return {
        "versions": len(dv_ids),
        "cases": cases_cnt,
        "events": events_cnt,
        "analyses": len(analyses),
        "models": models_cnt,
        "simulations": sims_cnt,
        "reports": reports_cnt,
        "has_dependencies": has_deps,
    }


def delete_dataset_and_artifacts(dataset: Dataset, confirm: bool = False) -> dict:
    """Delete dataset, authorized dependent records, and unreferenced artifact files."""
    from app.models.analytics import AnalysisRun
    from app.models.ml import ModelRun
    from app.models.modules import Report
    from app.services.reporting import resolve_report_path

    deps = get_dataset_dependencies(dataset)
    if deps["has_dependencies"] and not confirm:
        raise DatasetHasDependenciesError(deps)

    dv_ids = [v.id for v in dataset.versions]
    files_to_delete: list[str] = []

    for v in dataset.versions:
        other_refs = DatasetVersion.query.filter(
            DatasetVersion.storage_key == v.storage_key,
            DatasetVersion.dataset_id != dataset.id,
        ).count()
        if other_refs == 0:
            try:
                files_to_delete.append(resolve_storage_path(v.storage_key))
            except ValueError:
                pass

    if dv_ids:
        analyses = AnalysisRun.query.filter(AnalysisRun.dataset_version_id.in_(dv_ids)).all()
        ar_ids = [a.id for a in analyses]

        reports = Report.query.filter(
            db.or_(
                Report.dataset_version_id.in_(dv_ids),
                Report.analysis_run_id.in_(ar_ids) if ar_ids else False,
            )
        ).all()
        for rep in reports:
            try:
                files_to_delete.append(resolve_report_path(rep.storage_key))
            except ValueError:
                pass
            db.session.delete(rep)

        models = ModelRun.query.filter(ModelRun.dataset_version_id.in_(dv_ids)).all()
        for m in models:
            if m.artifact_key:
                files_to_delete.append(
                    os.path.join(current_app.instance_path, "models", m.artifact_key)
                )
            db.session.delete(m)

        for ar in analyses:
            db.session.delete(ar)

    db.session.delete(dataset)
    db.session.flush()

    for fpath in files_to_delete:
        try:
            if fpath and os.path.exists(fpath):
                os.remove(fpath)
        except OSError:
            pass

    return {"deleted": dataset.id, "dependencies_removed": deps, "dv_ids": dv_ids}
