def generate_deterministic_recommendations(
    kpis: dict,
    bottlenecks: dict,
    variants: dict,
    performance: dict,
) -> list[dict]:
    """
    Generate evidence-backed recommendations from deterministic operational rules.
    """
    recs: list[dict] = []

    bn_items = (bottlenecks or {}).get("items", [])
    if bn_items:
        top = bn_items[0]
        if top["estimated_excess_seconds_total"] > 0:
            recs.append(
                {
                    "evidence_id": "EV-BN-001",
                    "category": "bottleneck",
                    "priority": "high",
                    "title": f"Investigate delay in transition {top['transition']}",
                    "metric_value": f"{top['median_gap_seconds'] / 3600:.1f}h median gap ({top['affected_cases']} cases)",
                    "sample_size": top["affected_cases"],
                    "suggested_action": (
                        f"Review handoff capacity and queue triggers between '{top['source']}' and '{top['target']}'."
                    ),
                    "limitation": "Inter-event gap does not separate waiting from active service time without lifecycle pairs.",
                }
            )

    rework_rate = (kpis or {}).get("rework_rate")
    total_cases = (kpis or {}).get("total_cases", 0)
    if rework_rate is not None and rework_rate >= 0.10:
        recs.append(
            {
                "evidence_id": "EV-RW-001",
                "category": "rework",
                "priority": "high" if rework_rate >= 0.2 else "medium",
                "title": "Reduce repeated activity loops (rework)",
                "metric_value": f"{rework_rate * 100:.1f}% of cases ({kpis.get('rework_case_count', 0)}/{total_cases})",
                "sample_size": total_cases,
                "suggested_action": "Audit root causes of repeated steps and add upfront validation before handoffs.",
                "limitation": "Some repeated activities may represent expected multi-stage business loops.",
            }
        )

    sla_rate = (kpis or {}).get("sla_breach_rate")
    completed_cases = (kpis or {}).get("completed_cases", 0)
    if sla_rate is not None and sla_rate >= 0.15:
        recs.append(
            {
                "evidence_id": "EV-SLA-001",
                "category": "sla",
                "priority": "high",
                "title": "Address elevated SLA breach rate",
                "metric_value": f"{sla_rate * 100:.1f}% breached ({kpis.get('sla_breach_count', 0)}/{completed_cases} completed)",
                "sample_size": completed_cases,
                "suggested_action": "Target the top delay transitions and test additional capacity in Simulation Studio.",
                "limitation": "Ongoing incomplete cases are tracked separately from completed SLA breaches.",
            }
        )

    var_items = (variants or {}).get("items", [])
    if len(var_items) >= 3:
        top1_share = var_items[0]["share"]
        if top1_share < 0.40:
            recs.append(
                {
                    "evidence_id": "EV-VAR-001",
                    "category": "standardization",
                    "priority": "medium",
                    "title": "High process fragmentation across variants",
                    "metric_value": f"Top variant covers {top1_share * 100:.1f}% across {len(var_items)} variants",
                    "sample_size": total_cases,
                    "suggested_action": "Standardize exception paths and compare non-compliant deviations in Conformance.",
                    "limitation": "Variant counts depend on activity granularity in the source event log.",
                }
            )

    resources = (performance or {}).get("resources", [])
    if len(resources) >= 2:
        top_res = resources[0]
        med_events = sorted(r["event_count"] for r in resources)[len(resources) // 2]
        if med_events > 0 and top_res["event_count"] > med_events * 2:
            recs.append(
                {
                    "evidence_id": "EV-RES-001",
                    "category": "workload",
                    "priority": "low",
                    "title": f"Review workload concentration on {top_res['resource']}",
                    "metric_value": f"{top_res['event_count']} events vs {med_events} median across resources",
                    "sample_size": len(resources),
                    "suggested_action": "Check whether automated/system accounts or shift schedules explain the concentration.",
                    "limitation": "Workload reflects event counts only, not resource capacity or working hours.",
                }
            )

    return recs
