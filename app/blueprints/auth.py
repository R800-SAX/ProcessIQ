from flask import (
    Blueprint,
    abort,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_login import current_user, login_required, login_user, logout_user

from app.extensions import db
from app.models.core import AuditLog, Membership, Project, User, Workspace
from app.services.authorization import (
    ROLE_RANK,
    get_membership,
    has_workspace_role,
    record_audit,
)
from app.services.dashboard_service import build_user_dashboard_context

auth_bp = Blueprint("auth", __name__)


@auth_bp.get("/login")
def login_page():
    if current_user.is_authenticated:
        return redirect(url_for("auth.workspaces_page"))
    return render_template("auth/login.html")


@auth_bp.post("/login")
def login_submit():
    email = (request.form.get("email") or "").strip().lower()
    password = request.form.get("password") or ""
    user = User.query.filter_by(email=email).first()
    if not user or not user.is_active or not user.check_password(password):
        flash("Invalid email or password.", "danger")
        return render_template("auth/login.html"), 401

    session.clear()
    login_user(user)
    return redirect(url_for("auth.workspaces_page"))


@auth_bp.get("/register")
def register_page():
    if current_user.is_authenticated:
        return redirect(url_for("auth.workspaces_page"))
    return render_template("auth/register.html")


@auth_bp.post("/register")
def register_submit():
    email = (request.form.get("email") or "").strip().lower()
    display_name = (request.form.get("display_name") or "").strip()
    password = request.form.get("password") or ""

    if not email or "@" not in email or len(password) < 8 or not display_name:
        flash("Please provide a valid name, email, and password (8+ chars).", "danger")
        return render_template("auth/register.html"), 422

    if User.query.filter_by(email=email).first():
        flash("An account with this email already exists.", "danger")
        return render_template("auth/register.html"), 409

    user = User(email=email, display_name=display_name)
    user.set_password(password)
    db.session.add(user)
    db.session.commit()

    session.clear()
    login_user(user)
    return redirect(url_for("auth.workspaces_page"))


@auth_bp.post("/logout")
@login_required
def logout_submit():
    logout_user()
    session.clear()
    return redirect(url_for("public.landing"))


@auth_bp.get("/workspaces")
@login_required
def workspaces_page():
    ctx = build_user_dashboard_context(current_user.id)
    return render_template("workspace/index.html", global_nav="home", **ctx)


@auth_bp.get("/projects")
@login_required
def global_projects_page():
    ctx = build_user_dashboard_context(current_user.id)
    return render_template("workspace/global_section.html", global_nav="projects", section="projects", **ctx)


@auth_bp.get("/datasets")
@login_required
def global_datasets_page():
    ctx = build_user_dashboard_context(current_user.id)
    return render_template("workspace/global_section.html", global_nav="datasets", section="datasets", **ctx)


@auth_bp.get("/analytics")
@login_required
def global_analytics_page():
    ctx = build_user_dashboard_context(current_user.id)
    return render_template("workspace/global_section.html", global_nav="analytics", section="analytics", **ctx)


@auth_bp.get("/reports")
@login_required
def global_reports_page():
    ctx = build_user_dashboard_context(current_user.id)
    return render_template("workspace/global_section.html", global_nav="reports", section="reports", **ctx)


@auth_bp.get("/settings")
@login_required
def global_settings_page():
    ctx = build_user_dashboard_context(current_user.id)
    return render_template("workspace/global_section.html", global_nav="settings", section="settings", **ctx)


@auth_bp.get("/help")
@login_required
def global_help_page():
    ctx = build_user_dashboard_context(current_user.id)
    return render_template("workspace/global_section.html", global_nav="help", section="help", **ctx)


@auth_bp.post("/workspaces")
@login_required
def create_workspace_form():
    name = (request.form.get("name") or "").strip()
    if not name:
        flash("Workspace name is required.", "danger")
        return redirect(url_for("auth.workspaces_page"))

    ws = Workspace(name=name, owner_id=current_user.id)
    db.session.add(ws)
    db.session.flush()
    db.session.add(Membership(workspace_id=ws.id, user_id=current_user.id, role="owner"))
    record_audit(ws.id, "workspace.create", "workspace", ws.id)
    db.session.commit()
    flash("Workspace created.", "success")
    return redirect(url_for("auth.workspaces_page"))


@auth_bp.get("/workspaces/<wid>")
@login_required
def workspace_detail_page(wid: str):
    membership = get_membership(wid)
    if not membership:
        abort(403)
    workspace = db.session.get(Workspace, wid)
    if not workspace:
        abort(404)
    projects = Project.query.filter_by(workspace_id=wid).all()
    members = Membership.query.filter_by(workspace_id=wid).all()
    is_admin = has_workspace_role(wid, "admin")
    audit_logs = (
        AuditLog.query.filter_by(workspace_id=wid)
        .order_by(AuditLog.created_at.desc())
        .limit(10)
        .all()
        if is_admin
        else []
    )
    return render_template(
        "workspace/detail.html",
        workspace=workspace,
        membership=membership,
        projects=projects,
        members=members,
        is_admin=is_admin,
        audit_logs=audit_logs,
    )


@auth_bp.post("/workspaces/<wid>/projects")
@login_required
def create_project_form(wid: str):
    if not has_workspace_role(wid, "admin"):
        abort(403)
    name = (request.form.get("name") or "").strip()
    industry = (request.form.get("industry") or "general").strip()
    sla_hours_raw = (request.form.get("sla_hours") or "").strip()
    sla_seconds = int(sla_hours_raw) * 3600 if sla_hours_raw.isdigit() and int(sla_hours_raw) > 0 else None

    if not name:
        flash("Project name is required.", "danger")
        return redirect(url_for("auth.workspace_detail_page", wid=wid))

    project = Project(
        workspace_id=wid,
        name=name,
        industry=industry,
        sla_seconds=sla_seconds,
    )
    db.session.add(project)
    db.session.flush()
    record_audit(wid, "project.create", "project", project.id)
    db.session.commit()
    flash("Project created.", "success")
    return redirect(url_for("auth.workspace_detail_page", wid=wid))


@auth_bp.post("/workspaces/<wid>/members")
@login_required
def add_member_form(wid: str):
    actor_m = get_membership(wid)
    if not actor_m or not has_workspace_role(wid, "admin"):
        abort(403)
    email = (request.form.get("email") or "").strip().lower()
    role = (request.form.get("role") or "viewer").strip()
    if role not in ROLE_RANK or (role == "owner" and actor_m.role != "owner"):
        flash("Invalid or unauthorized role.", "danger")
        return redirect(url_for("auth.workspace_detail_page", wid=wid))

    user = User.query.filter_by(email=email).first()
    if not user:
        flash("No registered user found with that email.", "danger")
        return redirect(url_for("auth.workspace_detail_page", wid=wid))

    if Membership.query.filter_by(workspace_id=wid, user_id=user.id).first():
        flash("User is already a member of this workspace.", "warning")
        return redirect(url_for("auth.workspace_detail_page", wid=wid))

    db.session.add(Membership(workspace_id=wid, user_id=user.id, role=role))
    record_audit(wid, "member.add", "membership", user.id)
    db.session.commit()
    flash("Member added.", "success")
    return redirect(url_for("auth.workspace_detail_page", wid=wid))
