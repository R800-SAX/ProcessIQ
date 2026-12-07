import os

from dotenv import load_dotenv
from flask import Flask, g, jsonify
from werkzeug.middleware.proxy_fix import ProxyFix

from app.api.v1 import api_v1_bp
from app.blueprints.auth import auth_bp
from app.blueprints.bi import bi_bp
from app.blueprints.project_modules import project_modules_bp
from app.blueprints.public import public_bp
from app.config import (
    CONFIG_MAP,
    ProductionConfig,
    TestingConfig,
    build_engine_options,
    normalize_database_url,
)
from app.extensions import csrf, db, limiter, login_manager, migrate
from app.utils.logging import configure_logging


def create_app(config_name: str | None = None) -> Flask:
    """Create and configure the ProcessIQ Flask application."""
    load_dotenv()

    env_name = (
        config_name or os.environ.get("FLASK_ENV", "development")
    ).lower()
    config_cls = CONFIG_MAP.get(env_name, CONFIG_MAP["development"])

    if config_cls is ProductionConfig:
        ProductionConfig.validate()

    instance_path = os.environ.get("INSTANCE_PATH") or (
        "/tmp/processiq_instance"
        if (os.environ.get("VERCEL") or os.environ.get("RENDER"))
        else None
    )
    app = Flask(
        __name__,
        instance_relative_config=True,
        instance_path=instance_path,
    )
    app.config.from_object(config_cls)

    if config_cls is not TestingConfig:
        env_secret = os.environ.get("SECRET_KEY")
        if env_secret:
            app.config["SECRET_KEY"] = env_secret
        env_db_url = os.environ.get("DATABASE_URL")
        if env_db_url:
            normalized_url = normalize_database_url(env_db_url)
            app.config["SQLALCHEMY_DATABASE_URI"] = normalized_url
            app.config["SQLALCHEMY_ENGINE_OPTIONS"] = build_engine_options(normalized_url)

    if config_cls is ProductionConfig:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    os.makedirs(app.instance_path, exist_ok=True)
    upload_dir = app.config.get("UPLOAD_DIR", "instance/uploads")
    if not os.path.isabs(upload_dir):
        upload_dir = os.path.join(os.getcwd(), upload_dir)
    os.makedirs(upload_dir, exist_ok=True)

    configure_logging(app)

    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    login_manager.login_view = "auth.login_page"
    csrf.init_app(app)
    limiter.init_app(app)

    with app.app_context():
        from app import models as _models  # noqa: F401

    app.register_blueprint(public_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(project_modules_bp)
    app.register_blueprint(bi_bp)
    app.register_blueprint(api_v1_bp)

    @app.after_request
    def _security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    @app.cli.command("seed-demo")
    def seed_demo_command():
        """Seed a synthetic demo user, workspace, project, dataset, and analysis."""
        from app.models.core import Membership, Project, User, Workspace
        from app.services.analysis import run_analysis_sync
        from app.services.ingestion import (
            commit_dataset_version,
            save_dataframe_dataset,
            validate_dataset_version,
        )
        from datasets.demo.generator import DEMO_CATALOG, generate_demo_dataframe

        email = "demo@processiq.local"
        user = User.query.filter_by(email=email).first()
        if not user:
            user = User(email=email, display_name="Demo Analyst")
            user.set_password("ProcessIQDemo123!")
            db.session.add(user)
            db.session.flush()

        ws = Workspace.query.filter_by(owner_id=user.id).first()
        if not ws:
            ws = Workspace(name="Demo Operations Workspace", owner_id=user.id)
            db.session.add(ws)
            db.session.flush()
            db.session.add(Membership(workspace_id=ws.id, user_id=user.id, role="owner"))

        meta = DEMO_CATALOG["ecommerce"]
        proj = Project.query.filter_by(workspace_id=ws.id).first()
        if not proj:
            proj = Project(
                workspace_id=ws.id,
                name="Demo E-Commerce Fulfillment",
                industry=meta["industry"],
                sla_seconds=meta["sla_seconds"],
            )
            db.session.add(proj)
            db.session.flush()

            df = generate_demo_dataframe("ecommerce", seed=42)
            rule = {"terminal_activities": meta["terminal_activities"]}
            dv = save_dataframe_dataset(
                project_id=proj.id,
                user_id=user.id,
                name=meta["name"],
                df=df,
                completion_rule=rule,
                is_synthetic=True,
            )
            validate_dataset_version(dv, dv.mapping_json, "UTC", rule)
            commit_dataset_version(dv, "UTC")
            run_analysis_sync(proj, dv)

        db.session.commit()
        print(f"Seeded demo account: {email} / ProcessIQDemo123! (project={proj.id})")

    @app.errorhandler(404)
    def handle_404(err):
        return (
            jsonify(
                {
                    "error": {
                        "code": "NOT_FOUND",
                        "message": "The requested resource was not found.",
                        "details": {},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            404,
        )

    @app.errorhandler(500)
    def handle_500(err):
        app.logger.exception("Unhandled server error")
        return (
            jsonify(
                {
                    "error": {
                        "code": "INTERNAL_ERROR",
                        "message": "An unexpected error occurred.",
                        "details": {},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            500,
        )

    return app
