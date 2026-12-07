from flask import Blueprint, g, jsonify, request
from flask_login import current_user
from pydantic import BaseModel, Field, ValidationError

from app.extensions import db
from app.models.core import Membership, Project, User, Workspace
from app.services.authorization import (
    ROLE_RANK,
    record_audit,
    require_project_role,
    require_workspace_role,
)

workspaces_api_bp = Blueprint("workspaces_api", __name__)


class WorkspaceCreatePayload(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class MemberAddPayload(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    role: str = Field(default="viewer")


class MemberUpdatePayload(BaseModel):
    role: str


class ProjectCreatePayload(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    industry: str = Field(default="general", max_length=64)
    timezone: str = Field(default="UTC", max_length=64)
    sla_seconds: int | None = Field(default=None, ge=1)


class ProjectUpdatePayload(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    industry: str | None = Field(default=None, max_length=64)
    timezone: str | None = Field(default=None, max_length=64)
    sla_seconds: int | None = Field(default=None, ge=1)


@workspaces_api_bp.get("/workspaces")
def list_workspaces():
    if not current_user.is_authenticated:
        return (
            jsonify(
                {
                    "error": {
                        "code": "UNAUTHENTICATED",
                        "message": "Authentication required.",
                        "details": {},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            401,
        )
    memberships = Membership.query.filter_by(user_id=current_user.id).all()
    items = [
        {
            "id": m.workspace.id,
            "name": m.workspace.name,
            "role": m.role,
            "created_at": m.workspace.created_at.isoformat(),
        }
        for m in memberships
    ]
    return jsonify({"data": items, "meta": {"count": len(items)}}), 200


@workspaces_api_bp.post("/workspaces")
def create_workspace():
    if not current_user.is_authenticated:
        return (
            jsonify(
                {
                    "error": {
                        "code": "UNAUTHENTICATED",
                        "message": "Authentication required.",
                        "details": {},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            401,
        )
    try:
        payload = WorkspaceCreatePayload.model_validate(
            request.get_json(silent=True) or {}
        )
    except ValidationError as exc:
        return (
            jsonify(
                {
                    "error": {
                        "code": "VALIDATION_ERROR",
                        "message": "Invalid workspace payload.",
                        "details": {"errors": exc.errors()},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            422,
        )

    ws = Workspace(name=payload.name.strip(), owner_id=current_user.id)
    db.session.add(ws)
    db.session.flush()

    membership = Membership(
        workspace_id=ws.id, user_id=current_user.id, role="owner"
    )
    db.session.add(membership)
    record_audit(ws.id, "workspace.create", "workspace", ws.id)
    db.session.commit()

    return (
        jsonify(
            {
                "data": {
                    "id": ws.id,
                    "name": ws.name,
                    "role": "owner",
                    "created_at": ws.created_at.isoformat(),
                },
                "meta": {},
            }
        ),
        201,
    )


@workspaces_api_bp.patch("/workspaces/<wid>")
def update_workspace(wid: str):
    _, err = require_workspace_role(wid, min_role="admin")
    if err:
        return jsonify(err[0]), err[1]

    try:
        payload = WorkspaceCreatePayload.model_validate(
            request.get_json(silent=True) or {}
        )
    except ValidationError as exc:
        return (
            jsonify(
                {
                    "error": {
                        "code": "VALIDATION_ERROR",
                        "message": "Invalid workspace name.",
                        "details": {"errors": exc.errors()},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            422,
        )

    ws = db.session.get(Workspace, wid)
    if not ws:
        return (
            jsonify(
                {
                    "error": {"code": "NOT_FOUND", "message": "Workspace not found.", "details": {}},
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            404,
        )

    ws.name = payload.name.strip()
    record_audit(wid, "workspace.update", "workspace", wid)
    db.session.commit()
    return jsonify({"data": {"id": ws.id, "name": ws.name}, "meta": {}}), 200


@workspaces_api_bp.delete("/workspaces/<wid>")
def delete_workspace(wid: str):
    _, err = require_workspace_role(wid, min_role="owner")
    if err:
        return jsonify(err[0]), err[1]

    ws = db.session.get(Workspace, wid)
    if not ws:
        return (
            jsonify(
                {
                    "error": {"code": "NOT_FOUND", "message": "Workspace not found.", "details": {}},
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            404,
        )

    db.session.delete(ws)
    db.session.commit()
    return jsonify({"data": {"deleted": wid}, "meta": {}}), 200


@workspaces_api_bp.get("/workspaces/<wid>/members")
def list_members(wid: str):
    _, err = require_workspace_role(wid, min_role="viewer")
    if err:
        return jsonify(err[0]), err[1]

    memberships = Membership.query.filter_by(workspace_id=wid).all()
    items = [
        {
            "user_id": m.user_id,
            "email": m.user.email,
            "display_name": m.user.display_name,
            "role": m.role,
        }
        for m in memberships
    ]
    return jsonify({"data": items, "meta": {"count": len(items)}}), 200


@workspaces_api_bp.post("/workspaces/<wid>/members")
def add_member(wid: str):
    actor_membership, err = require_workspace_role(wid, min_role="admin")
    if err:
        return jsonify(err[0]), err[1]

    try:
        payload = MemberAddPayload.model_validate(request.get_json(silent=True) or {})
    except ValidationError as exc:
        return (
            jsonify(
                {
                    "error": {
                        "code": "VALIDATION_ERROR",
                        "message": "Invalid member payload.",
                        "details": {"errors": exc.errors()},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            422,
        )

    if payload.role not in ROLE_RANK:
        return (
            jsonify(
                {
                    "error": {
                        "code": "VALIDATION_ERROR",
                        "message": "Invalid role.",
                        "details": {},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            422,
        )

    if payload.role == "owner" and actor_membership.role != "owner":
        return (
            jsonify(
                {
                    "error": {
                        "code": "FORBIDDEN",
                        "message": "Only workspace owners can assign owner role.",
                        "details": {},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            403,
        )

    user = User.query.filter_by(email=payload.email.strip().lower()).first()
    if not user:
        return (
            jsonify(
                {
                    "error": {
                        "code": "NOT_FOUND",
                        "message": "User not found.",
                        "details": {},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            404,
        )

    if Membership.query.filter_by(workspace_id=wid, user_id=user.id).first():
        return (
            jsonify(
                {
                    "error": {
                        "code": "CONFLICT",
                        "message": "User is already a member of this workspace.",
                        "details": {},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            409,
        )

    m = Membership(workspace_id=wid, user_id=user.id, role=payload.role)
    db.session.add(m)
    record_audit(wid, "member.add", "membership", user.id)
    db.session.commit()

    return (
        jsonify(
            {
                "data": {
                    "user_id": user.id,
                    "email": user.email,
                    "display_name": user.display_name,
                    "role": m.role,
                },
                "meta": {},
            }
        ),
        201,
    )


@workspaces_api_bp.patch("/workspaces/<wid>/members/<uid>")
def update_member(wid: str, uid: str):
    actor_membership, err = require_workspace_role(wid, min_role="admin")
    if err:
        return jsonify(err[0]), err[1]

    try:
        payload = MemberUpdatePayload.model_validate(
            request.get_json(silent=True) or {}
        )
    except ValidationError as exc:
        return (
            jsonify(
                {
                    "error": {
                        "code": "VALIDATION_ERROR",
                        "message": "Invalid role payload.",
                        "details": {"errors": exc.errors()},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            422,
        )

    if payload.role not in ROLE_RANK:
        return (
            jsonify(
                {
                    "error": {
                        "code": "VALIDATION_ERROR",
                        "message": "Invalid role.",
                        "details": {},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            422,
        )

    target = Membership.query.filter_by(workspace_id=wid, user_id=uid).first()
    if not target:
        return (
            jsonify(
                {
                    "error": {
                        "code": "NOT_FOUND",
                        "message": "Membership not found.",
                        "details": {},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            404,
        )

    if (target.role == "owner" or payload.role == "owner") and actor_membership.role != "owner":
        return (
            jsonify(
                {
                    "error": {
                        "code": "FORBIDDEN",
                        "message": "Only workspace owners can modify owner roles.",
                        "details": {},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            403,
        )

    target.role = payload.role
    record_audit(wid, "member.update", "membership", uid)
    db.session.commit()

    return (
        jsonify({"data": {"user_id": uid, "role": target.role}, "meta": {}}),
        200,
    )


@workspaces_api_bp.delete("/workspaces/<wid>/members/<uid>")
def remove_member(wid: str, uid: str):
    actor_membership, err = require_workspace_role(wid, min_role="admin")
    if err:
        return jsonify(err[0]), err[1]

    target = Membership.query.filter_by(workspace_id=wid, user_id=uid).first()
    if not target:
        return (
            jsonify(
                {
                    "error": {
                        "code": "NOT_FOUND",
                        "message": "Membership not found.",
                        "details": {},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            404,
        )

    if target.role == "owner" and actor_membership.role != "owner":
        return (
            jsonify(
                {
                    "error": {
                        "code": "FORBIDDEN",
                        "message": "Only workspace owners can remove an owner.",
                        "details": {},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            403,
        )

    if target.role == "owner":
        owner_count = Membership.query.filter_by(
            workspace_id=wid, role="owner"
        ).count()
        if owner_count <= 1:
            return (
                jsonify(
                    {
                        "error": {
                            "code": "CONFLICT",
                            "message": "Cannot remove the last workspace owner.",
                            "details": {},
                        },
                        "request_id": getattr(g, "request_id", None),
                    }
                ),
                409,
            )

    db.session.delete(target)
    record_audit(wid, "member.remove", "membership", uid)
    db.session.commit()
    return jsonify({"data": {"removed": uid}, "meta": {}}), 200


@workspaces_api_bp.get("/workspaces/<wid>/projects")
def list_projects(wid: str):
    _, err = require_workspace_role(wid, min_role="viewer")
    if err:
        return jsonify(err[0]), err[1]

    projects = Project.query.filter_by(workspace_id=wid).all()
    items = [
        {
            "id": p.id,
            "workspace_id": p.workspace_id,
            "name": p.name,
            "industry": p.industry,
            "timezone": p.timezone,
            "sla_seconds": p.sla_seconds,
            "created_at": p.created_at.isoformat(),
        }
        for p in projects
    ]
    return jsonify({"data": items, "meta": {"count": len(items)}}), 200


@workspaces_api_bp.post("/workspaces/<wid>/projects")
def create_project(wid: str):
    _, err = require_workspace_role(wid, min_role="admin")
    if err:
        return jsonify(err[0]), err[1]

    try:
        payload = ProjectCreatePayload.model_validate(
            request.get_json(silent=True) or {}
        )
    except ValidationError as exc:
        return (
            jsonify(
                {
                    "error": {
                        "code": "VALIDATION_ERROR",
                        "message": "Invalid project payload.",
                        "details": {"errors": exc.errors()},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            422,
        )

    project = Project(
        workspace_id=wid,
        name=payload.name.strip(),
        industry=payload.industry.strip(),
        timezone=payload.timezone.strip(),
        sla_seconds=payload.sla_seconds,
    )
    db.session.add(project)
    db.session.flush()
    record_audit(wid, "project.create", "project", project.id)
    db.session.commit()

    return (
        jsonify(
            {
                "data": {
                    "id": project.id,
                    "workspace_id": project.workspace_id,
                    "name": project.name,
                    "industry": project.industry,
                    "timezone": project.timezone,
                    "sla_seconds": project.sla_seconds,
                    "created_at": project.created_at.isoformat(),
                },
                "meta": {},
            }
        ),
        201,
    )


@workspaces_api_bp.get("/projects/<pid>")
def get_project(pid: str):
    project, err = require_project_role(pid, min_role="viewer")
    if err:
        return jsonify(err[0]), err[1]

    return (
        jsonify(
            {
                "data": {
                    "id": project.id,
                    "workspace_id": project.workspace_id,
                    "name": project.name,
                    "industry": project.industry,
                    "timezone": project.timezone,
                    "sla_seconds": project.sla_seconds,
                    "created_at": project.created_at.isoformat(),
                },
                "meta": {},
            }
        ),
        200,
    )


@workspaces_api_bp.patch("/projects/<pid>")
def update_project(pid: str):
    project, err = require_project_role(pid, min_role="admin")
    if err:
        return jsonify(err[0]), err[1]

    try:
        payload = ProjectUpdatePayload.model_validate(
            request.get_json(silent=True) or {}
        )
    except ValidationError as exc:
        return (
            jsonify(
                {
                    "error": {
                        "code": "VALIDATION_ERROR",
                        "message": "Invalid project update payload.",
                        "details": {"errors": exc.errors()},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            422,
        )

    if payload.name is not None:
        project.name = payload.name.strip()
    if payload.industry is not None:
        project.industry = payload.industry.strip()
    if payload.timezone is not None:
        project.timezone = payload.timezone.strip()
    if payload.sla_seconds is not None:
        project.sla_seconds = payload.sla_seconds

    record_audit(project.workspace_id, "project.update", "project", project.id)
    db.session.commit()

    return (
        jsonify(
            {
                "data": {
                    "id": project.id,
                    "workspace_id": project.workspace_id,
                    "name": project.name,
                    "industry": project.industry,
                    "timezone": project.timezone,
                    "sla_seconds": project.sla_seconds,
                },
                "meta": {},
            }
        ),
        200,
    )


@workspaces_api_bp.delete("/projects/<pid>")
def delete_project(pid: str):
    project, err = require_project_role(pid, min_role="admin")
    if err:
        return jsonify(err[0]), err[1]

    ws_id = project.workspace_id
    db.session.delete(project)
    record_audit(ws_id, "project.delete", "project", pid)
    db.session.commit()
    return jsonify({"data": {"deleted": pid}, "meta": {}}), 200
