import random

import numpy as np
import simpy


def _run_single_replication(
    seed: int,
    horizon_hours: float,
    arrival_rate_per_hour: float,
    activities: list[dict],
    sla_hours: float | None,
) -> dict:
    """Run one SimPy discrete-event replication over a sequential/bounded workflow."""
    rng = random.Random(seed)
    env = simpy.Environment()

    resources = {
        a["name"]: simpy.Resource(env, capacity=max(int(a["capacity"]), 1))
        for a in activities
    }
    busy_time = {a["name"]: 0.0 for a in activities}
    cycle_times: list[float] = []
    wait_times: list[float] = []

    def process_case():
        start = env.now
        total_wait = 0.0
        for act in activities:
            if rng.random() > act.get("probability", 1.0):
                continue
            res = resources[act["name"]]
            req_time = env.now
            with res.request() as req:
                yield req
                total_wait += env.now - req_time
                srv = max(rng.expovariate(1.0 / max(act["service_hours"], 0.05)), 0.01)
                busy_time[act["name"]] += min(srv, max(horizon_hours - env.now, 0.0))
                yield env.timeout(srv)
        cycle_times.append(env.now - start)
        wait_times.append(total_wait)

    def arrivals():
        while env.now < horizon_hours:
            inter = rng.expovariate(max(arrival_rate_per_hour, 0.01))
            yield env.timeout(inter)
            if env.now < horizon_hours:
                env.process(process_case())

    env.process(arrivals())
    env.run(until=horizon_hours)

    completed = len(cycle_times)
    med_cycle = float(np.median(cycle_times)) if cycle_times else 0.0
    med_wait = float(np.median(wait_times)) if wait_times else 0.0
    breach_rate = (
        sum(1 for ct in cycle_times if ct > sla_hours) / completed
        if (sla_hours is not None and completed > 0)
        else None
    )
    avg_util = float(
        np.mean(
            [
                min(busy_time[a["name"]] / (horizon_hours * max(int(a["capacity"]), 1)), 1.0)
                for a in activities
            ]
        )
    )
    return {
        "completed": completed,
        "median_cycle_hours": med_cycle,
        "median_wait_hours": med_wait,
        "sla_breach_rate": breach_rate,
        "avg_utilization": avg_util,
    }


def run_what_if_simulation(
    graph_payload: dict,
    kpis_payload: dict,
    scenario_params: dict,
    seed: int = 42,
    replications: int = 30,
) -> dict:
    """
    Compare baseline vs scenario using SimPy discrete-event simulation.

    Uses comparable random seeds across baseline and scenario replications.
    """
    nodes = graph_payload.get("nodes", [])
    edges = graph_payload.get("edges", [])
    if not nodes:
        raise ValueError("No process nodes available for simulation.")

    # Derive synthetic baseline activity parameters from observed graph
    incoming_gap_hours = {}
    for e in edges:
        tgt = e["target"]
        incoming_gap_hours.setdefault(tgt, []).append(e["median_gap_seconds"] / 3600.0)

    base_cap = max(int(scenario_params.get("base_capacity", 2)), 1)
    speedup = float(scenario_params.get("service_time_multiplier", 1.0))
    if speedup <= 0:
        raise ValueError("service_time_multiplier must be positive.")

    arrival_mult = float(scenario_params.get("arrival_rate_multiplier", 1.0))
    if arrival_mult <= 0:
        raise ValueError("arrival_rate_multiplier must be positive.")

    horizon_hours = float(scenario_params.get("horizon_hours", 168.0))
    if horizon_hours <= 0 or horizon_hours > 8760:
        raise ValueError("horizon_hours must be between 1 and 8760.")

    capacity_overrides = scenario_params.get("capacity_overrides", {})
    skip_activities = set(scenario_params.get("skip_activities", []))

    base_arrival_per_hour = max((kpis_payload.get("throughput_per_day") or 12.0) / 24.0, 0.2)
    sla_seconds = kpis_payload.get("sla_seconds")
    sla_hours = (sla_seconds / 3600.0) if sla_seconds else None

    base_activities = []
    scen_activities = []
    for n in nodes[:8]:
        name = n["id"]
        gaps = incoming_gap_hours.get(name, [1.5])
        est_srv = max(min(float(np.median(gaps)) * 0.25, 8.0), 0.2)
        base_activities.append({"name": name, "capacity": base_cap, "service_hours": est_srv, "probability": 1.0})
        if name not in skip_activities:
            scen_cap = max(int(capacity_overrides.get(name, base_cap)), 1)
            scen_activities.append(
                {
                    "name": name,
                    "capacity": scen_cap,
                    "service_hours": est_srv * speedup,
                    "probability": 1.0,
                }
            )

    if not scen_activities:
        raise ValueError("Scenario cannot skip all activities.")

    base_reps = [
        _run_single_replication(seed + i, horizon_hours, base_arrival_per_hour, base_activities, sla_hours)
        for i in range(replications)
    ]
    scen_reps = [
        _run_single_replication(
            seed + i, horizon_hours, base_arrival_per_hour * arrival_mult, scen_activities, sla_hours
        )
        for i in range(replications)
    ]

    def _agg(reps: list[dict]) -> dict:
        cycles = [r["median_cycle_hours"] for r in reps]
        waits = [r["median_wait_hours"] for r in reps]
        comps = [r["completed"] for r in reps]
        utils = [r["avg_utilization"] for r in reps]
        breaches = [r["sla_breach_rate"] for r in reps if r["sla_breach_rate"] is not None]
        return {
            "completed_mean": round(float(np.mean(comps)), 2),
            "cycle_hours_mean": round(float(np.mean(cycles)), 2),
            "cycle_hours_p10": round(float(np.percentile(cycles, 10)), 2),
            "cycle_hours_p90": round(float(np.percentile(cycles, 90)), 2),
            "wait_hours_mean": round(float(np.mean(waits)), 2),
            "utilization_mean": round(float(np.mean(utils)), 4),
            "sla_breach_rate_mean": round(float(np.mean(breaches)), 4) if breaches else None,
        }

    return {
        "baseline": _agg(base_reps),
        "scenario": _agg(scen_reps),
        "assumptions": {
            "horizon_hours": horizon_hours,
            "replications": replications,
            "seed": seed,
            "note": (
                "Service times are synthetic estimates derived from observed inter-event gaps "
                "unless lifecycle start/complete pairs are provided. Simulation is decision support, not a guaranteed forecast."
            ),
        },
    }
