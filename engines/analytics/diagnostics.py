from collections import Counter, defaultdict

import numpy as np
from scipy import stats


def compute_bottlenecks(dfg_result: dict) -> dict:
    """
    Rank DFG transitions by affected cases, median/P90 inter-event gap, and excess time.

    Explicitly notes that timestamp-only logs measure inter-event time, not queue vs service time.
    """
    edges = dfg_result.get("edges", [])
    if not edges:
        return {
            "items": [],
            "caveat": "No transitions available to evaluate bottlenecks.",
        }

    all_medians = [e["median_gap_seconds"] for e in edges]
    baseline_gap = float(np.median(all_medians)) if all_medians else 0.0

    ranked = []
    for e in edges:
        excess_per_occ = max(e["median_gap_seconds"] - baseline_gap, 0.0)
        total_excess = excess_per_occ * e["count"]
        ranked.append(
            {
                "source": e["source"],
                "target": e["target"],
                "transition": f"{e['source']} -> {e['target']}",
                "occurrences": e["count"],
                "affected_cases": e["case_count"],
                "median_gap_seconds": e["median_gap_seconds"],
                "p90_gap_seconds": e["p90_gap_seconds"],
                "baseline_gap_seconds": round(baseline_gap, 2),
                "estimated_excess_seconds_total": round(total_excess, 2),
            }
        )

    ranked.sort(key=lambda r: r["estimated_excess_seconds_total"], reverse=True)
    return {
        "items": ranked,
        "baseline_gap_seconds": round(baseline_gap, 2),
        "caveat": (
            "Gaps represent inter-event time between consecutive timestamps. "
            "Waiting vs. processing time is not separated without start/complete lifecycle pairs."
        ),
    }


def compute_performance(cases_events: dict[str, list[dict]]) -> dict:
    """Compute activity statistics and resource workload (event/case counts)."""
    act_incoming_gaps: defaultdict[str, list[float]] = defaultdict(list)
    act_counts: Counter[str] = Counter()
    act_cases: defaultdict[str, set[str]] = defaultdict(set)
    act_costs: defaultdict[str, list[float]] = defaultdict(list)

    res_events: Counter[str] = Counter()
    res_cases: defaultdict[str, set[str]] = defaultdict(set)

    for cid, evs in cases_events.items():
        sorted_evs = sorted(evs, key=lambda e: (e["event_at"], e["source_row"]))
        for idx, ev in enumerate(sorted_evs):
            act = ev["activity"]
            act_counts[act] += 1
            act_cases[act].add(cid)
            if ev.get("cost") is not None:
                act_costs[act].append(float(ev["cost"]))
            if idx > 0:
                gap = max(
                    (ev["event_at"] - sorted_evs[idx - 1]["event_at"]).total_seconds(),
                    0.0,
                )
                act_incoming_gaps[act].append(gap)
            res = ev.get("resource")
            if res:
                res_events[res] += 1
                res_cases[res].add(cid)

    activities = []
    for act, count in act_counts.items():
        gaps = act_incoming_gaps.get(act, [])
        costs = act_costs.get(act, [])
        activities.append(
            {
                "activity": act,
                "event_count": count,
                "case_count": len(act_cases[act]),
                "median_incoming_gap_seconds": (
                    round(float(np.median(gaps)), 2) if gaps else None
                ),
                "p90_incoming_gap_seconds": (
                    round(float(np.percentile(gaps, 90)), 2) if gaps else None
                ),
                "total_cost": round(sum(costs), 2) if costs else None,
            }
        )
    activities.sort(key=lambda a: a["event_count"], reverse=True)

    resources = [
        {
            "resource": res,
            "event_count": cnt,
            "case_count": len(res_cases[res]),
        }
        for res, cnt in res_events.most_common()
    ]

    return {
        "activities": activities,
        "resources": resources,
        "workload_note": "Resource workload reflects assigned event/case counts, not capacity utilization.",
    }


def compute_conformance(
    cases_events: dict[str, list[dict]],
    allowed_transitions: list[list[str]],
    allowed_starts: list[str] | None = None,
    allowed_ends: list[str] | None = None,
) -> dict:
    """Compare observed case transitions and start/end activities against a reference workflow."""
    allowed_set = {(t[0], t[1]) for t in allowed_transitions if len(t) == 2}
    starts_set = set(allowed_starts or [])
    ends_set = set(allowed_ends or [])

    unexpected_counter: Counter[tuple[str, str]] = Counter()
    deviating_cases = []
    compliant_count = 0

    for cid, evs in cases_events.items():
        sorted_evs = sorted(evs, key=lambda e: (e["event_at"], e["source_row"]))
        if not sorted_evs:
            continue
        reasons = []
        if starts_set and sorted_evs[0]["activity"] not in starts_set:
            reasons.append(f"Unexpected start: {sorted_evs[0]['activity']}")
        if ends_set and sorted_evs[-1]["activity"] not in ends_set:
            reasons.append(f"Unexpected end: {sorted_evs[-1]['activity']}")

        for idx in range(1, len(sorted_evs)):
            pair = (sorted_evs[idx - 1]["activity"], sorted_evs[idx]["activity"])
            if allowed_set and pair not in allowed_set:
                unexpected_counter[pair] += 1
                reasons.append(f"Unexpected transition: {pair[0]} -> {pair[1]}")

        if reasons:
            deviating_cases.append({"case_id": cid, "deviations": reasons})
        else:
            compliant_count += 1

    total = len(cases_events)
    return {
        "total_cases": total,
        "compliant_cases": compliant_count,
        "non_compliant_cases": len(deviating_cases),
        "compliance_rate": round(compliant_count / total, 4) if total else None,
        "unexpected_transitions": [
            {"source": s, "target": t, "count": cnt}
            for (s, t), cnt in unexpected_counter.most_common()
        ],
        "deviating_cases": deviating_cases[:100],
        "note": "Transition-based conformance check against configured reference transitions.",
    }


def compute_root_cause(
    cases_meta: list[dict],
    cases_events: dict[str, list[dict]],
    min_group_size: int = 5,
) -> dict:
    """Explore cycle-time associations across departments/initial resources using Kruskal-Wallis."""
    groups: defaultdict[str, list[float]] = defaultdict(list)

    for c in cases_meta:
        if c["completed"] is not True:
            continue
        evs = sorted(
            cases_events.get(c["case_id"], []),
            key=lambda e: (e["event_at"], e["source_row"]),
        )
        if not evs:
            continue
        dur = max((evs[-1]["event_at"] - evs[0]["event_at"]).total_seconds(), 0.0)
        depts = [
            e.get("attributes_json", {}).get("department")
            for e in evs
            if e.get("attributes_json", {}).get("department")
        ]
        label = depts[-1] if depts else (evs[0].get("resource") or "Unassigned")
        groups[str(label)].append(dur)

    eligible = {k: v for k, v in groups.items() if len(v) >= min_group_size}
    group_summaries = [
        {
            "group": k,
            "sample_count": len(v),
            "median_seconds": round(float(np.median(v)), 2),
            "p90_seconds": round(float(np.percentile(v, 90)), 2),
        }
        for k, v in sorted(eligible.items(), key=lambda kv: np.median(kv[1]), reverse=True)
    ]

    p_value = None
    h_stat = None
    if len(eligible) >= 2:
        try:
            h_stat, p_value = stats.kruskal(*eligible.values())
            h_stat = round(float(h_stat), 4)
            p_value = round(float(p_value), 6)
        except ValueError:
            pass

    return {
        "groups": group_summaries,
        "kruskal_h": h_stat,
        "p_value": p_value,
        "min_group_size": min_group_size,
        "caveat": "Statistical associations across groups do not imply causality.",
    }
