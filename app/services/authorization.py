from flask import g
from flask_login import current_user

from app.extensions import db
from app.models.core import AuditLog, Membership, Project

ROLE_RANK = {
    "viewer": 1,
    "analyst": 2,
    "admin": 3,
    "owner": 4,
}


def get_membership(workspace_id: str, user_id: str | None = None) -> Membership | None:
    """Return the user's membership in a workspace, or None."""
    uid = user_id or (current_user.id if current_user.is_authenticated else None)
    if not uid:
        return None
    return Membership.query.filter_by(workspace_id=workspace_id, user_id=uid).first()


def has_workspace_role(workspace_id: str, min_role: str = "viewer") -> bool:
    """Check if the current user has at least `min_role` in `workspace_id`."""
    membership = get_membership(workspace_id)
    if not membership:
        return False
    return ROLE_RANK.get(membership.role, 0) >= ROLE_RANK.get(min_role, 999)


def require_workspace_role(workspace_id: str, min_role: str = "viewer") -> tuple[Membership | None, tuple | None]:
    """Return (membership, None) if authorized, or (None, error_response_tuple)."""
    if not current_user.is_authenticated:
        return None, (
            {
                "error": {
                    "code": "UNAUTHENTICATED",
                    "message": "Authentication required.",
                    "details": {},
                },
                "request_id": getattr(g, "request_id", None),
            },
            401,
        )
    membership = get_membership(workspace_id)
    if not membership or ROLE_RANK.get(membership.role, 0) < ROLE_RANK.get(min_role, 999):
        return None, (
            {
                "error": {
                    "code": "FORBIDDEN",
                    "message": "You do not have permission for this workspace action.",
                    "details": {},
                },
                "request_id": getattr(g, "request_id", None),
            },
            403,
        )
    return membership, None


def require_project_role(project_id: str, min_role: str = "viewer") -> tuple[Project | None, tuple | None]:
    """Load project and verify current user has at least `min_role` in its workspace."""
    project = db.session.get(Project, project_id)
    if not project:
        return None, (
            {
                "error": {
                    "code": "NOT_FOUND",
                    "message": "Project not found.",
                    "details": {},
                },
                "request_id": getattr(g, "request_id", None),
            },
            404,
        )
    _, err = require_workspace_role(project.workspace_id, min_role=min_role)
    if err:
        return None, err
    return project, None


def record_audit(
    workspace_id: str,
    action: str,
    target_type: str,
    target_id: str | None = None,
    actor_id: str | None = None,
) -> None:
    """Record a workspace-scoped audit log entry."""
    uid = actor_id or (current_user.id if current_user.is_authenticated else None)
    entry = AuditLog(
        workspace_id=workspace_id,
        actor_id=uid,
        action=action,
        target_type=target_type,
        target_id=target_id,
    )
    db.session.add(entry)
