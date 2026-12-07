import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.inspection import permutation_importance
from sklearn.metrics import (
    mean_absolute_error,
    median_absolute_error,
    r2_score,
    root_mean_squared_error,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

NUMERIC_FEATURES = [
    "elapsed_seconds",
    "event_count",
    "unique_activities",
    "repeat_count",
    "last_gap_seconds",
    "hour_of_day",
    "day_of_week",
]
CATEGORICAL_FEATURES = ["current_activity", "previous_activity"]


def extract_prefix_features(prefix_events: list[dict]) -> dict:
    """
    Extract strictly leakage-free features from a case prefix up to cutoff.

    Never reads final duration, future events, or case_id.
    """
    sorted_evs = sorted(prefix_events, key=lambda e: (e["event_at"], e["source_row"]))
    first_ts = sorted_evs[0]["event_at"]
    curr_ev = sorted_evs[-1]
    curr_ts = curr_ev["event_at"]
    acts = [e["activity"] for e in sorted_evs]
    last_gap = (
        max((curr_ts - sorted_evs[-2]["event_at"]).total_seconds(), 0.0)
        if len(sorted_evs) > 1
        else 0.0
    )
    return {
        "elapsed_seconds": max((curr_ts - first_ts).total_seconds(), 0.0),
        "event_count": len(sorted_evs),
        "unique_activities": len(set(acts)),
        "repeat_count": len(acts) - len(set(acts)),
        "last_gap_seconds": last_gap,
        "hour_of_day": curr_ts.hour,
        "day_of_week": curr_ts.weekday(),
        "current_activity": curr_ev["activity"],
        "previous_activity": (
            sorted_evs[-2]["activity"] if len(sorted_evs) > 1 else "__START__"
        ),
    }


def _make_preprocessor() -> ColumnTransformer:
    return ColumnTransformer(
        transformers=[
            ("num", "passthrough", NUMERIC_FEATURES),
            (
                "cat",
                OneHotEncoder(handle_unknown="ignore", sparse_output=False),
                CATEGORICAL_FEATURES,
            ),
        ]
    )


def train_remaining_time_model(
    cases_meta: list[dict],
    cases_events: dict[str, list[dict]],
    min_cases: int = 100,
    random_state: int = 42,
) -> dict:
    """
    Train and compare RandomForestRegressor and HistGradientBoostingRegressor
    against a historical median baseline using chronological case split.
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
        }

    case_records = []
    for c in target_cases:
        evs = sorted(
            cases_events.get(c["case_id"], []),
            key=lambda e: (e["event_at"], e["source_row"]),
        )
        if len(evs) < 2:
            continue
        case_records.append((evs[0]["event_at"], c["case_id"], evs))

    case_records.sort(key=lambda item: item[0])
    split_idx = int(len(case_records) * 0.8)
    train_cases = case_records[:split_idx]
    test_cases = case_records[split_idx:]

    if len(train_cases) < 20 or len(test_cases) < 10:
        return {
            "status": "insufficient_data",
            "reason": "Not enough multi-event cases for chronological train/test split.",
        }

    def _build_rows(case_list):
        rows = []
        targets = []
        for _, _, evs in case_list:
            end_ts = evs[-1]["event_at"]
            for k in range(1, len(evs)):
                prefix = evs[:k]
                feat = extract_prefix_features(prefix)
                rem = max((end_ts - prefix[-1]["event_at"]).total_seconds(), 0.0)
                rows.append(feat)
                targets.append(rem)
        return pd.DataFrame(rows), np.array(targets, dtype=float)

    X_train, y_train = _build_rows(train_cases)
    X_test, y_test = _build_rows(test_cases)

    # Historical median baseline by current_activity
    act_medians = (
        X_train.assign(target=y_train)
        .groupby("current_activity")["target"]
        .median()
        .to_dict()
    )
    global_med = float(np.median(y_train))
    baseline_preds = np.array(
        [act_medians.get(a, global_med) for a in X_test["current_activity"]],
        dtype=float,
    )
    baseline_mae = float(mean_absolute_error(y_test, baseline_preds))
    baseline_rmse = float(root_mean_squared_error(y_test, baseline_preds))

    candidates = {
        "HistGradientBoostingRegressor": HistGradientBoostingRegressor(
            max_iter=100, random_state=random_state
        ),
        "RandomForestRegressor": RandomForestRegressor(
            n_estimators=80, max_depth=12, random_state=random_state, n_jobs=-1
        ),
    }

    comparison = [
        {
            "model": "Baseline (Activity Median)",
            "mae_seconds": round(baseline_mae, 2),
            "rmse_seconds": round(baseline_rmse, 2),
            "r2": round(float(r2_score(y_test, baseline_preds)), 4),
        }
    ]

    best_name = None
    best_pipeline = None
    best_preds = None
    best_mae = float("inf")

    for name, estimator in candidates.items():
        pipe = Pipeline(steps=[("prep", _make_preprocessor()), ("model", estimator)])
        pipe.fit(X_train, y_train)
        preds = np.clip(pipe.predict(X_test), 0.0, None)
        mae = float(mean_absolute_error(y_test, preds))
        rmse = float(root_mean_squared_error(y_test, preds))
        r2 = float(r2_score(y_test, preds))
        comparison.append(
            {
                "model": name,
                "mae_seconds": round(mae, 2),
                "rmse_seconds": round(rmse, 2),
                "r2": round(r2, 4),
            }
        )
        if mae < best_mae:
            best_mae = mae
            best_name = name
            best_pipeline = pipe
            best_preds = preds

    residuals = y_test - best_preds
    p10_res = float(np.percentile(residuals, 10))
    p90_res = float(np.percentile(residuals, 90))

    # Permutation importance on held-out test set
    perm = permutation_importance(
        best_pipeline,
        X_test,
        y_test,
        n_repeats=5,
        random_state=random_state,
        scoring="neg_mean_absolute_error",
    )
    feat_names = list(X_test.columns)
    feature_importance = sorted(
        [
            {"feature": feat_names[i], "importance": round(float(perm.importances_mean[i]), 2)}
            for i in range(len(feat_names))
        ],
        key=lambda x: x["importance"],
        reverse=True,
    )

    metrics = {
        "train_cases": len(train_cases),
        "test_cases": len(test_cases),
        "train_prefixes": len(X_train),
        "test_prefixes": len(X_test),
        "baseline_mae_seconds": round(baseline_mae, 2),
        "mae_seconds": round(float(mean_absolute_error(y_test, best_preds)), 2),
        "rmse_seconds": round(float(root_mean_squared_error(y_test, best_preds)), 2),
        "medae_seconds": round(float(median_absolute_error(y_test, best_preds)), 2),
        "r2": round(float(r2_score(y_test, best_preds)), 4),
        "residual_p10_seconds": round(p10_res, 2),
        "residual_p90_seconds": round(p90_res, 2),
        "model_comparison": comparison,
        "feature_importance": feature_importance,
    }

    step = max(len(y_test) // 150, 1)
    actual_vs_predicted = [
        {
            "actual_hours": round(float(y_test[i]) / 3600.0, 2),
            "predicted_hours": round(float(best_preds[i]) / 3600.0, 2),
        }
        for i in range(0, len(y_test), step)
    ][:150]

    return {
        "status": "completed",
        "algorithm": best_name,
        "basis": basis,
        "pipeline": best_pipeline,
        "feature_schema": {
            "numeric": NUMERIC_FEATURES,
            "categorical": CATEGORICAL_FEATURES,
        },
        "metrics": metrics,
        "actual_vs_predicted": actual_vs_predicted,
    }
