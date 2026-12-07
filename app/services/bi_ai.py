import json
import re

from flask import current_app

from app.services.ai_service import get_ai_status
from engines.bi.chart_query import recommend_charts


def generate_chart_config_from_prompt(prompt: str, schema: list[dict]) -> dict:
    """
    Convert a natural-language request into a validated chart configuration.
    Uses Gemini when configured, falling back deterministically to schema matching.
    """
    cols = [c["name"] for c in schema]
    nums = [c["name"] for c in schema if c["logical_type"] == "numeric"]
    cats = [c["name"] for c in schema if c["logical_type"] == "text"]
    dates = [c["name"] for c in schema if c["logical_type"] == "datetime"]

    ai_status = get_ai_status()
    if ai_status["connected"]:
        try:
            from google import genai

            client = genai.Client(api_key=current_app.config["GEMINI_API_KEY"])
            model_name = current_app.config.get("GEMINI_MODEL") or "gemini-2.0-flash"
            sys_prompt = (
                "Return ONLY valid JSON with keys: chart_type (column|bar|line|area|pie|donut|scatter|histogram|kpi), "
                "x_column, y_column, aggregation (sum|avg|count), title. "
                f"Available columns: {schema}. User request: {prompt}"
            )
            resp = client.models.generate_content(model=model_name, contents=sys_prompt)
            raw = (resp.text or "").strip()
            m = re.search(r"\{.*\}", raw, re.DOTALL)
            if m:
                cfg = json.loads(m.group(0))
                if cfg.get("x_column") in cols or cfg.get("y_column") in cols:
                    return {"config": cfg, "mode": "gemini", "provider": ai_status["provider"]}
        except (ImportError, RuntimeError, ValueError, OSError):
            pass

    # Deterministic schema-aware fallback
    p_low = prompt.lower()
    chart_type = "column"
    if any(w in p_low for w in ("trend", "monthly", "daily", "over time", "line")):
        chart_type = "line"
    elif any(w in p_low for w in ("share", "proportion", "donut", "pie")):
        chart_type = "donut"
    elif any(w in p_low for w in ("scatter", "correlation", "vs")):
        chart_type = "scatter"
    elif any(w in p_low for w in ("distribution", "histogram")):
        chart_type = "histogram"
    elif any(w in p_low for w in ("top", "compare", "bar")):
        chart_type = "bar"

    x_col = next((c for c in cols if c.lower() in p_low), None)
    y_col = next((c for c in nums if c.lower() in p_low), None)

    if chart_type == "line" and dates and not x_col:
        x_col = dates[0]
    if not x_col:
        x_col = cats[0] if cats else (dates[0] if dates else (cols[0] if cols else None))
    if not y_col and nums:
        y_col = nums[0]

    return {
        "config": {
            "chart_type": chart_type,
            "x_column": x_col,
            "y_column": y_col,
            "aggregation": "avg" if "avg" in p_low or "average" in p_low else "sum",
            "title": prompt[:80],
        },
        "mode": "deterministic_fallback",
        "provider": ai_status["provider"],
    }


def generate_dashboard_layout_from_prompt(prompt: str, schema: list[dict]) -> dict:
    """Generate a multi-widget GridStack dashboard layout from schema + prompt."""
    recs = recommend_charts(schema)
    widgets = []
    positions = [(0, 0, 6, 4), (6, 0, 6, 4), (0, 4, 6, 4), (6, 4, 6, 4)]
    for idx, rec in enumerate(recs[:4]):
        x, y, w, h = positions[idx]
        widgets.append(
            {
                "widget_type": "chart",
                "title": rec["title"],
                "layout": {"x": x, "y": y, "w": w, "h": h},
                "config": rec,
            }
        )
    return {
        "title": prompt[:80] or "AI Generated Dashboard",
        "widgets": widgets,
        "mode": "deterministic_fallback" if not get_ai_status()["connected"] else "gemini",
    }
