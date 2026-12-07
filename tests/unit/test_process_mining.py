from datetime import UTC, datetime, timedelta

from engines.analytics.diagnostics import compute_bottlenecks, compute_conformance
from engines.analytics.kpis import compute_kpis
from engines.process_mining.dfg import build_dfg_and_variants


def test_dfg_variants_and_tie_breaking():
    t0 = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
    cases_events = {
        "c1": [
            {"activity": "B", "event_at": t0, "source_row": 2, "resource": "R1"},
            {"activity": "A", "event_at": t0, "source_row": 1, "resource": "R1"},
            {"activity": "C", "event_at": t0 + timedelta(hours=2), "source_row": 3, "resource": "R2"},
        ],
        "c2": [
            {"activity": "A", "event_at": t0, "source_row": 4, "resource": "R1"},
            {"activity": "B", "event_at": t0 + timedelta(hours=1), "source_row": 5, "resource": "R1"},
            {"activity": "B", "event_at": t0 + timedelta(hours=3), "source_row": 6, "resource": "R1"},
            {"activity": "C", "event_at": t0 + timedelta(hours=4), "source_row": 7, "resource": "R2"},
        ],
    }
    res = build_dfg_and_variants(cases_events)
    assert res["model_type"] == "directly_follows_graph"
    # Tied timestamps in c1 preserve source_row 1 (A) before source_row 2 (B)
    seqs = {tuple(v["sequence"]): v["case_count"] for v in res["variants"]}
    assert seqs[("A", "B", "C")] == 1
    assert seqs[("A", "B", "B", "C")] == 1

    bn = compute_bottlenecks(res)
    assert len(bn["items"]) > 0
    assert "inter-event time" in bn["caveat"]


def test_kpis_incomplete_cases_and_sla():
    t0 = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
    cases_meta = [
        {"case_id": "c1", "completed": True},
        {"case_id": "c2", "completed": False},
    ]
    cases_events = {
        "c1": [
            {"activity": "Start", "event_at": t0, "source_row": 1},
            {"activity": "End", "event_at": t0 + timedelta(hours=10), "source_row": 2},
        ],
        "c2": [
            {"activity": "Start", "event_at": t0, "source_row": 3},
            {"activity": "Wait", "event_at": t0 + timedelta(hours=100), "source_row": 4},
        ],
    }
    kpis = compute_kpis(cases_meta, cases_events, sla_seconds=3600 * 8)
    assert kpis["total_cases"] == 2
    assert kpis["completed_cases"] == 1
    assert kpis["incomplete_cases"] == 1
    assert kpis["median_cycle_time_seconds"] == 36000.0
    assert kpis["sla_breach_count"] == 1
    assert kpis["sla_breach_rate"] == 1.0
    assert kpis["ongoing_overdue_count"] == 1


def test_conformance_detects_unexpected_transitions():
    t0 = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
    cases_events = {
        "c1": [
            {"activity": "Start", "event_at": t0, "source_row": 1},
            {"activity": "End", "event_at": t0 + timedelta(hours=1), "source_row": 2},
        ],
        "c2": [
            {"activity": "Start", "event_at": t0, "source_row": 3},
            {"activity": "Bypass", "event_at": t0 + timedelta(hours=1), "source_row": 4},
            {"activity": "End", "event_at": t0 + timedelta(hours=2), "source_row": 5},
        ],
    }
    conf = compute_conformance(
        cases_events,
        allowed_transitions=[["Start", "End"]],
        allowed_starts=["Start"],
        allowed_ends=["End"],
    )
    assert conf["compliant_cases"] == 1
    assert conf["non_compliant_cases"] == 1
    assert conf["compliance_rate"] == 0.5
