import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler


def detect_anomalies(
    cases_meta: list[dict],
    cases_events: dict[str, list[dict]],
    min_cases: int = 50,
    random_state: int = 42,
) -> dict:
    """
    Detect unusual completed cases using IQR baseline and IsolationForest.

    Anomaly scores are exploratory indicators, not probabilities or proof of fraud.
    """
    completed = [c for c in cases_meta if c["completed"] is True]
    basis = "completed_cases"
    target_cases = completed
    if not completed and len(cases_meta) >= min_cases:
        target_cases = cases_meta
        basis = "observed_cases"

    if len(target_cases) < min_cases:
        return {
            "status": "insufficient_data",
            "reason": f"Requires at least {min_cases} cases (found {len(target_cases)}).",
            "anomalies": [],
        }

    records = []
    for c in target_cases:
        evs = sorted(
            cases_events.get(c["case_id"], []),
            key=lambda e: (e["event_at"], e["source_row"]),
        )
        if not evs:
            continue
        dur = max((evs[-1]["event_at"] - evs[0]["event_at"]).total_seconds(), 0.0)
        acts = [e["activity"] for e in evs]
        costs = [float(e["cost"]) for e in evs if e.get("cost") is not None]
        records.append(
            {
                "case_id": c["case_id"],
                "external_case_id": c["external_case_id"],
                "duration_seconds": dur,
                "event_count": len(evs),
                "unique_activities": len(set(acts)),
                "repeat_count": len(acts) - len(set(acts)),
                "total_cost": sum(costs) if costs else 0.0,
            }
        )

    X = np.array(
        [
            [
                r["duration_seconds"],
                r["event_count"],
                r["unique_activities"],
                r["repeat_count"],
                r["total_cost"],
            ]
            for r in records
        ],
        dtype=float,
    )
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X)

    clf = IsolationForest(
        n_estimators=100, contamination=0.05, random_state=random_state
    )
    preds = clf.fit_predict(X_scaled)
    raw_scores = -clf.decision_function(X_scaled)  # higher = more anomalous

    # Baseline IQR upper bound on duration
    durs = X[:, 0]
    q1, q3 = np.percentile(durs, [25, 75])
    iqr_upper = float(q3 + 1.5 * (q3 - q1))

    med_dur = float(np.median(durs))
    med_events = float(np.median(X[:, 1]))

    ranked = []
    for idx, r in enumerate(records):
        evidence = []
        if r["duration_seconds"] > iqr_upper:
            evidence.append(
                f"Duration {r['duration_seconds'] / 3600:.1f}h exceeds IQR upper bound {iqr_upper / 3600:.1f}h"
            )
        if r["repeat_count"] > 0:
            evidence.append(f"Contains {r['repeat_count']} repeated activity step(s)")
        if r["event_count"] > med_events * 1.5:
            evidence.append(
                f"Event count ({r['event_count']}) above median ({med_events:.0f})"
            )

        ranked.append(
            {
                "case_id": r["case_id"],
                "external_case_id": r["external_case_id"],
                "anomaly_score": round(float(raw_scores[idx]), 4),
                "is_flagged": bool(preds[idx] == -1),
                "iqr_flagged": bool(r["duration_seconds"] > iqr_upper),
                "duration_seconds": round(r["duration_seconds"], 2),
                "event_count": r["event_count"],
                "repeat_count": r["repeat_count"],
                "evidence": evidence or ["Multivariate feature combination outlier"],
            }
        )

    ranked.sort(key=lambda item: item["anomaly_score"], reverse=True)
    flagged_count = sum(1 for r in ranked if r["is_flagged"])
    iqr_flagged_count = sum(1 for r in ranked if r["iqr_flagged"])

    hist_counts, hist_edges = np.histogram(raw_scores, bins=min(12, max(len(raw_scores), 1)))
    score_histogram = {
        "labels": [f"{hist_edges[i]:.3f} to {hist_edges[i + 1]:.3f}" for i in range(len(hist_counts))],
        "counts": [int(c) for c in hist_counts],
    }

    return {
        "status": "completed",
        "algorithm": "IsolationForest + IQR",
        "basis": basis,
        "metrics": {
            "completed_cases_evaluated": len(records),
            "flagged_count": flagged_count,
            "iqr_flagged_count": iqr_flagged_count,
            "iqr_duration_upper_seconds": round(iqr_upper, 2),
            "median_duration_seconds": round(med_dur, 2),
        },
        "score_histogram": score_histogram,
        "anomalies": ranked[:50],
        "caveat": "Anomaly scores are exploratory indicators, not probabilities or proof of fraud.",
    }
