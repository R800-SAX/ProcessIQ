from collections import defaultdict

import numpy as np


def compute_kpis(
    cases_meta: list[dict],
    cases_events: dict[str, list[dict]],
    sla_seconds: int | None = None,
) -> dict:
    """
    Compute cohort-aware process KPIs per Section 8 specification.

    Distinguishes completed cycle time from observed span when incomplete cases exist.
    Never divides by zero; returns None for undefined metrics.
    """
    total_cases = len(cases_meta)
    completed_durations: list[float] = []
    observed_spans: list[float] = []
    unknown_completion_count = 0
    incomplete_count = 0
    rework_cases = 0
    sla_breaches = 0
    ongoing_overdue = 0

    daily_completed: defaultdict[str, int] = defaultdict(int)
    daily_started: defaultdict[str, int] = defaultdict(int)

    for c in cases_meta:
        cid = c["case_id"]
        evs = sorted(
            cases_events.get(cid, []), key=lambda e: (e["event_at"], e["source_row"])
        )
        if not evs:
            continue

        span = max((evs[-1]["event_at"] - evs[0]["event_at"]).total_seconds(), 0.0)
        observed_spans.append(span)
        daily_started[evs[0]["event_at"].strftime("%Y-%m-%d")] += 1

        acts = [e["activity"] for e in evs]
        if len(acts) != len(set(acts)):
            rework_cases += 1

        c_attrs = c.get("attributes_json") or {}
        case_sla = (
            float(sla_seconds)
            if sla_seconds is not None
            else (float(c_attrs["sla_hours"]) * 3600.0 if c_attrs.get("sla_hours") else None)
        )

        if c["completed"] is True:
            completed_durations.append(span)
            daily_completed[evs[-1]["event_at"].strftime("%Y-%m-%d")] += 1
            if case_sla is not None and span > case_sla:
                sla_breaches += 1
        elif c["completed"] is False:
            incomplete_count += 1
            if case_sla is not None and span > case_sla:
                ongoing_overdue += 1
        else:
            unknown_completion_count += 1

    completed_count = len(completed_durations)
    median_cycle = (
        round(float(np.median(completed_durations)), 2) if completed_count > 0 else None
    )
    p90_cycle = (
        round(float(np.percentile(completed_durations, 90)), 2)
        if completed_count > 0
        else None
    )
    median_span = (
        round(float(np.median(observed_spans)), 2) if observed_spans else None
    )
    p90_span = (
        round(float(np.percentile(observed_spans, 90)), 2) if observed_spans else None
    )

    has_any_sla = sla_seconds is not None or any(
        (c.get("attributes_json") or {}).get("sla_hours") for c in cases_meta
    )
    sla_breach_rate = (
        round(sla_breaches / completed_count, 4)
        if (has_any_sla and completed_count > 0)
        else None
    )
    rework_rate = round(rework_cases / total_cases, 4) if total_cases > 0 else None

    all_dates = sorted(set(daily_started.keys()) | set(daily_completed.keys()))
    trends = [
        {
            "date": d,
            "started_cases": daily_started.get(d, 0),
            "completed_cases": daily_completed.get(d, 0),
        }
        for d in all_dates
    ]

    # Cycle time histogram (uses completed durations if available, otherwise observed spans)
    hist_source = completed_durations if completed_durations else observed_spans
    hist_label = (
        "Completed Cycle Time (hours)"
        if completed_durations
        else "Observed Span (hours)"
    )
    cycle_time_histogram = {"labels": [], "counts": [], "metric_label": hist_label}
    if hist_source:
        hours_arr = np.array(hist_source, dtype=float) / 3600.0
        counts, bin_edges = np.histogram(hours_arr, bins=min(12, max(len(set(hours_arr)), 1)))
        cycle_time_histogram["labels"] = [
            f"{bin_edges[i]:.1f}-{bin_edges[i + 1]:.1f}h"
            for i in range(len(counts))
        ]
        cycle_time_histogram["counts"] = [int(c) for c in counts]

    # SLA performance breakdown for donut chart
    within_sla = (
        max(completed_count - sla_breaches, 0)
        if (has_any_sla and completed_count > 0)
        else 0
    )
    sla_breakdown = {
        "available": has_any_sla and completed_count > 0,
        "within_sla": within_sla,
        "breached": sla_breaches if has_any_sla else 0,
        "ongoing_overdue": ongoing_overdue if has_any_sla else 0,
        "unknown_completion": unknown_completion_count,
    }

    return {
        "total_cases": total_cases,
        "completed_cases": completed_count,
        "incomplete_cases": incomplete_count,
        "unknown_completion_cases": unknown_completion_count,
        "median_cycle_time_seconds": median_cycle,
        "p90_cycle_time_seconds": p90_cycle,
        "median_observed_span_seconds": median_span,
        "p90_observed_span_seconds": p90_span,
        "sla_seconds": sla_seconds,
        "sla_breach_count": sla_breaches if has_any_sla else None,
        "sla_breach_rate": sla_breach_rate,
        "ongoing_overdue_count": ongoing_overdue if has_any_sla else None,
        "rework_case_count": rework_cases,
        "rework_rate": rework_rate,
        "throughput_per_day": (
            round(completed_count / max(len(all_dates), 1), 2)
            if completed_count > 0
            else 0.0
        ),
        "trends": trends,
        "cycle_time_histogram": cycle_time_histogram,
        "sla_breakdown": sla_breakdown,
    }
