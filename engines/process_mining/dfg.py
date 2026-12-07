from collections import Counter, defaultdict

import networkx as nx
import numpy as np


def build_dfg_and_variants(cases_events: dict[str, list[dict]]) -> dict:
    """
    Build a Directly-Follows Graph (DFG) and workflow variants from sorted case events.

    Each event dict has: activity, event_at (datetime), source_row (int), resource, cost.
    Note: DFG is an observed transition graph, not a formal executable Petri net.
    """
    graph = nx.DiGraph()
    node_event_counts: Counter[str] = Counter()
    node_case_sets: defaultdict[str, set[str]] = defaultdict(set)
    edge_gaps: defaultdict[tuple[str, str], list[float]] = defaultdict(list)
    edge_case_sets: defaultdict[tuple[str, str], set[str]] = defaultdict(set)
    start_activities: Counter[str] = Counter()
    end_activities: Counter[str] = Counter()

    variant_cases: defaultdict[tuple[str, ...], list[dict]] = defaultdict(list)

    for case_id, events in cases_events.items():
        if not events:
            continue
        sorted_evs = sorted(events, key=lambda e: (e["event_at"], e["source_row"]))
        seq = tuple(e["activity"] for e in sorted_evs)
        start_activities[seq[0]] += 1
        end_activities[seq[-1]] += 1

        span_seconds = (
            sorted_evs[-1]["event_at"] - sorted_evs[0]["event_at"]
        ).total_seconds()
        has_rework = len(seq) != len(set(seq))
        variant_cases[seq].append(
            {
                "case_id": case_id,
                "duration_seconds": span_seconds,
                "has_rework": has_rework,
            }
        )

        for idx, ev in enumerate(sorted_evs):
            act = ev["activity"]
            node_event_counts[act] += 1
            node_case_sets[act].add(case_id)
            if idx > 0:
                prev_ev = sorted_evs[idx - 1]
                edge = (prev_ev["activity"], act)
                gap = (ev["event_at"] - prev_ev["event_at"]).total_seconds()
                edge_gaps[edge].append(max(gap, 0.0))
                edge_case_sets[edge].add(case_id)

    total_cases = len(cases_events)
    nodes = []
    for act, count in node_event_counts.items():
        case_count = len(node_case_sets[act])
        graph.add_node(act, count=count, case_count=case_count)
        nodes.append(
            {
                "id": act,
                "label": act,
                "count": count,
                "case_count": case_count,
                "case_coverage": round(case_count / total_cases, 4) if total_cases else 0.0,
                "is_start": start_activities.get(act, 0),
                "is_end": end_activities.get(act, 0),
            }
        )

    edges = []
    for (src, tgt), gaps in edge_gaps.items():
        arr = np.array(gaps, dtype=float)
        med = float(np.median(arr))
        p90 = float(np.percentile(arr, 90))
        case_count = len(edge_case_sets[(src, tgt)])
        graph.add_edge(src, tgt, count=len(gaps), median_gap_seconds=med, p90_gap_seconds=p90)
        edges.append(
            {
                "source": src,
                "target": tgt,
                "count": len(gaps),
                "case_count": case_count,
                "median_gap_seconds": round(med, 2),
                "p90_gap_seconds": round(p90, 2),
            }
        )

    edges.sort(key=lambda e: e["count"], reverse=True)
    nodes.sort(key=lambda n: n["count"], reverse=True)

    # Variants sorted by frequency descending
    sorted_variants = sorted(
        variant_cases.items(), key=lambda kv: len(kv[1]), reverse=True
    )
    variants = []
    cumulative = 0
    for rank, (seq, c_list) in enumerate(sorted_variants, start=1):
        cnt = len(c_list)
        cumulative += cnt
        durs = np.array([c["duration_seconds"] for c in c_list], dtype=float)
        rework_cnt = sum(1 for c in c_list if c["has_rework"])
        variants.append(
            {
                "rank": rank,
                "sequence": list(seq),
                "length": len(seq),
                "case_count": cnt,
                "share": round(cnt / total_cases, 4) if total_cases else 0.0,
                "cumulative_coverage": round(cumulative / total_cases, 4) if total_cases else 0.0,
                "median_duration_seconds": round(float(np.median(durs)), 2),
                "p90_duration_seconds": round(float(np.percentile(durs, 90)), 2),
                "rework_cases": rework_cnt,
            }
        )

    return {
        "model_type": "directly_follows_graph",
        "nodes": nodes,
        "edges": edges,
        "start_activities": dict(start_activities),
        "end_activities": dict(end_activities),
        "variants": variants,
    }
