from flask import Blueprint, render_template

public_bp = Blueprint("public", __name__)


@public_bp.get("/")
def landing():
    """Public landing page."""
    return render_template("landing.html")
