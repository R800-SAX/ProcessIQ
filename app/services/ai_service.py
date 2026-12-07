from flask import current_app
from pydantic import BaseModel

from app.extensions import db
from app.models.analytics import AnalysisRun
from app.models.modules import AIMessage, AISession
from app.services.analysis import get_analysis_payload
from engines.recommendations.rules import generate_deterministic_recommendations


class AIResponseSchema(BaseModel):
    answer: str
    cited_evidence_ids: list[str]
    mode: str
    provider: str


def get_ai_status() -> dict:
    """Return actual AI provider and connection status without exposing keys."""
    ai_enabled = bool(current_app.config.get("AI_ENABLED", False))
    api_key = bool(current_app.config.get("GEMINI_API_KEY", ""))
    model_name = current_app.config.get("GEMINI_MODEL", "") or "not configured"
    if ai_enabled and api_key:
        return {
            "provider": "Google Gemini (google-genai)",
            "model": model_name,
            "connected": True,
            "status_label": "Gemini Connected",
        }
    reason = (
        "AI_ENABLED is false"
        if not ai_enabled
        else "GEMINI_API_KEY is not configured"
    )
    return {
        "provider": "Deterministic Rule Engine (Fallback)",
        "model": "local-rules-v1",
        "connected": False,
        "status_label": f"Deterministic Fallback ({reason})",
    }


def build_recommendations_for_run(analysis_run_id: str) -> list[dict]:
    kpis = get_analysis_payload(analysis_run_id, "kpis") or {}
    bottlenecks = get_analysis_payload(analysis_run_id, "bottlenecks") or {}
    variants = get_analysis_payload(analysis_run_id, "variants") or {}
    performance = get_analysis_payload(analysis_run_id, "performance") or {}
    return generate_deterministic_recommendations(kpis, bottlenecks, variants, performance)


def answer_question(
    project_id: str,
    user_id: str | None,
    question: str,
    analysis_run: AnalysisRun | None = None,
) -> dict:
    """
    Answer user question using authorized aggregate evidence only.

    Falls back deterministically when AI_ENABLED is false or Gemini is unavailable.
    """
    session = AISession.query.filter_by(project_id=project_id, user_id=user_id).first()
    if not session:
        session = AISession(project_id=project_id, user_id=user_id)
        db.session.add(session)
        db.session.flush()

    db.session.add(
        AIMessage(session_id=session.id, role="user", content=question, evidence_json=[])
    )

    if not analysis_run:
        fallback = AIResponseSchema(
            answer=(
                "No completed analysis run is available yet. "
                "Please run an analysis first so I can cite evidence."
            ),
            cited_evidence_ids=[],
            mode="deterministic_fallback",
            provider="Deterministic Rule Engine",
        )
        db.session.add(
            AIMessage(
                session_id=session.id,
                role="assistant",
                content=fallback.answer,
                evidence_json=[],
            )
        )
        db.session.commit()
        return fallback.model_dump()

    recs = build_recommendations_for_run(analysis_run.id)
    kpis = get_analysis_payload(analysis_run.id, "kpis") or {}
    valid_ids = {r["evidence_id"] for r in recs}

    ai_enabled = current_app.config.get("AI_ENABLED", False)
    api_key = current_app.config.get("GEMINI_API_KEY", "")
    model_name = current_app.config.get("GEMINI_MODEL", "") or "gemini-2.0-flash"

    if ai_enabled and api_key:
        try:
            from google import genai

            client = genai.Client(api_key=api_key)
            context = (
                f"Aggregate KPIs: total_cases={kpis.get('total_cases')}, "
                f"completed={kpis.get('completed_cases')}, "
                f"median_cycle_h={(kpis.get('median_cycle_time_seconds') or 0)/3600:.1f}, "
                f"rework_rate={kpis.get('rework_rate')}. "
                f"Evidence items: {recs}"
            )
            prompt = (
                "You are ProcessIQ's analytical assistant. Answer concisely using ONLY the "
                "provided aggregate evidence. Cite evidence IDs like [EV-BN-001]. "
                "Distinguish observations from hypotheses.\n\n"
                f"{context}\n\nQuestion: {question}"
            )
            resp = client.models.generate_content(model=model_name, contents=prompt)
            text = (resp.text or "").strip()
            if text:
                cited = [eid for eid in valid_ids if eid in text]
                result = AIResponseSchema(
                    answer=text,
                    cited_evidence_ids=cited,
                    mode="gemini",
                    provider=f"Google Gemini ({model_name})",
                )
                db.session.add(
                    AIMessage(
                        session_id=session.id,
                        role="assistant",
                        content=result.answer,
                        evidence_json=result.cited_evidence_ids,
                    )
                )
                db.session.commit()
                return result.model_dump()
        except (ImportError, RuntimeError, ValueError, OSError) as exc:
            current_app.logger.warning(
                "Gemini fallback triggered: %s", exc.__class__.__name__
            )

    lines = [
        (
            f"Based on the latest analysis ({kpis.get('total_cases', 0)} cases, "
            f"{kpis.get('completed_cases', 0)} completed):"
        )
    ]
    cited_ids = []
    for r in recs[:3]:
        lines.append(
            f"- [{r['evidence_id']}] {r['title']}: {r['metric_value']}. {r['suggested_action']}"
        )
        cited_ids.append(r["evidence_id"])
    if not recs:
        lines.append("No high-priority bottleneck or rework rules were triggered for this dataset.")

    lines.append("(Mode: deterministic evidence summary — external AI is disabled or unconfigured.)")
    result = AIResponseSchema(
        answer="\n".join(lines),
        cited_evidence_ids=cited_ids,
        mode="deterministic_fallback",
        provider="Deterministic Rule Engine",
    )
    db.session.add(
        AIMessage(
            session_id=session.id,
            role="assistant",
            content=result.answer,
            evidence_json=result.cited_evidence_ids,
        )
    )
    db.session.commit()
    return result.model_dump()
