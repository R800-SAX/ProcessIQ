from flask import Blueprint, g, jsonify, request, session
from flask_login import current_user, login_user, logout_user
from pydantic import BaseModel, Field, ValidationError

from app.extensions import db
from app.models.core import User

auth_api_bp = Blueprint("auth_api", __name__, url_prefix="/auth")


class RegisterPayload(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(min_length=1, max_length=120)


class LoginPayload(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=128)


@auth_api_bp.post("/register")
def register():
    try:
        payload = RegisterPayload.model_validate(request.get_json(silent=True) or {})
    except ValidationError as exc:
        return (
            jsonify(
                {
                    "error": {
                        "code": "VALIDATION_ERROR",
                        "message": "Invalid registration payload.",
                        "details": {"errors": exc.errors()},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            422,
        )

    email = payload.email.strip().lower()
    if "@" not in email or "." not in email.split("@")[-1]:
        return (
            jsonify(
                {
                    "error": {
                        "code": "VALIDATION_ERROR",
                        "message": "Invalid email address.",
                        "details": {},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            422,
        )

    if User.query.filter_by(email=email).first():
        return (
            jsonify(
                {
                    "error": {
                        "code": "EMAIL_EXISTS",
                        "message": "An account with this email already exists.",
                        "details": {},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            409,
        )

    user = User(email=email, display_name=payload.display_name.strip())
    user.set_password(payload.password)
    db.session.add(user)
    db.session.commit()

    session.clear()
    login_user(user)

    return (
        jsonify(
            {
                "data": {
                    "id": user.id,
                    "email": user.email,
                    "display_name": user.display_name,
                },
                "meta": {},
            }
        ),
        201,
    )


@auth_api_bp.post("/login")
def login():
    try:
        payload = LoginPayload.model_validate(request.get_json(silent=True) or {})
    except ValidationError as exc:
        return (
            jsonify(
                {
                    "error": {
                        "code": "VALIDATION_ERROR",
                        "message": "Invalid login payload.",
                        "details": {"errors": exc.errors()},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            422,
        )

    email = payload.email.strip().lower()
    user = User.query.filter_by(email=email).first()
    if not user or not user.is_active or not user.check_password(payload.password):
        return (
            jsonify(
                {
                    "error": {
                        "code": "INVALID_CREDENTIALS",
                        "message": "Invalid email or password.",
                        "details": {},
                    },
                    "request_id": getattr(g, "request_id", None),
                }
            ),
            401,
        )

    session.clear()
    login_user(user)
    return (
        jsonify(
            {
                "data": {
                    "id": user.id,
                    "email": user.email,
                    "display_name": user.display_name,
                },
                "meta": {},
            }
        ),
        200,
    )


@auth_api_bp.post("/logout")
def logout():
    logout_user()
    session.clear()
    return jsonify({"data": {"status": "logged_out"}, "meta": {}}), 200


@auth_api_bp.get("/me")
def me():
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
    return (
        jsonify(
            {
                "data": {
                    "id": current_user.id,
                    "email": current_user.email,
                    "display_name": current_user.display_name,
                },
                "meta": {},
            }
        ),
        200,
    )
