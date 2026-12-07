from flask import Blueprint, jsonify
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.v1.analytics import analytics_api_bp
from app.api.v1.auth import auth_api_bp
from app.api.v1.bi import bi_api_bp
from app.api.v1.datasets import datasets_api_bp
from app.api.v1.ml import ml_api_bp
from app.api.v1.modules import modules_api_bp
from app.api.v1.workspaces import workspaces_api_bp
from app.extensions import db

api_v1_bp = Blueprint("api_v1", __name__, url_prefix="/api/v1")
api_v1_bp.register_blueprint(auth_api_bp)
api_v1_bp.register_blueprint(workspaces_api_bp)
api_v1_bp.register_blueprint(datasets_api_bp)
api_v1_bp.register_blueprint(analytics_api_bp)
api_v1_bp.register_blueprint(ml_api_bp)
api_v1_bp.register_blueprint(modules_api_bp)
api_v1_bp.register_blueprint(bi_api_bp)


@api_v1_bp.get("/health/live")
def health_live():
    """Liveness probe: confirms the web process is running."""
    return jsonify({"data": {"status": "ok"}, "meta": {}}), 200


@api_v1_bp.get("/health/ready")
def health_ready():
    """Readiness probe: verifies database connectivity."""
    try:
        db.session.execute(text("SELECT 1"))
        db_status = "ok"
    except SQLAlchemyError as exc:
        return (
            jsonify(
                {
                    "error": {
                        "code": "DEPENDENCY_UNAVAILABLE",
                        "message": "Database readiness check failed.",
                        "details": {"database": str(exc.__class__.__name__)},
                    }
                }
            ),
            503,
        )

    return (
        jsonify(
            {
                "data": {"status": "ready", "dependencies": {"database": db_status}},
                "meta": {},
            }
        ),
        200,
    )
