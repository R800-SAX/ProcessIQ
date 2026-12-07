import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from engines.prediction.remaining_time import (
    CATEGORICAL_FEATURES,
    NUMERIC_FEATURES,
    extract_prefix_features,
)


def train_sla_classifier(
    cases_meta: list[dict],
    cases_events: dict[str, list[dict]],
    sla_seconds: int | None,
    min_per_class: int = 20,
    random_state: int = 42,
) -> dict:
    """
    Train and compare LogisticRegression and RandomForestClassifier for SLA breach risk
    using chronological case split.
    """
    completed = [c for c in cases_meta if c["completed"] is True]
    target_cases = completed if completed else cases_meta

    case_records = []
    for c in target_cases:
        evs = sorted(
            cases_events.get(c["case_id"], []),
            key=lambda e: (e["event_at"], e["source_row"]),
        )
        if len(evs) < 2:
            continue
        c_attrs = c.get("attributes_json") or {}
        case_sla = (
            float(sla_seconds)
            if sla_seconds
            else (float(c_attrs["sla_hours"]) * 3600.0 if c_attrs.get("sla_hours") else None)
        )
        if not case_sla or case_sla <= 0:
            continue
        dur = max((evs[-1]["event_at"] - evs[0]["event_at"]).total_seconds(), 0.0)
        label = 1 if dur > case_sla else 0
        case_records.append((evs[0]["event_at"], c["case_id"], evs, label))

    if not case_records:
        return {
            "status": "insufficient_data",
            "reason": "SLA threshold (project sla_seconds or dataset sla_hours) is required.",
        }

    pos_cases = sum(1 for r in case_records if r[3] == 1)
    neg_cases = len(case_records) - pos_cases
    if pos_cases < min_per_class or neg_cases < min_per_class:
        return {
            "status": "insufficient_data",
            "reason": (
                f"Requires at least {min_per_class} positive (breach) and {min_per_class} negative "
                f"(within-SLA) multi-event cases (found {pos_cases} breaches, {neg_cases} within SLA)."
            ),
        }

    case_records.sort(key=lambda item: item[0])
    split_idx = int(len(case_records) * 0.8)
    train_cases = case_records[:split_idx]
    test_cases = case_records[split_idx:]

    def _build_rows(case_list):
        rows = []
        targets = []
        for _, _, evs, label in case_list:
            for k in range(1, len(evs)):
                rows.append(extract_prefix_features(evs[:k]))
                targets.append(label)
        return pd.DataFrame(rows), np.array(targets, dtype=int)

    X_train, y_train = _build_rows(train_cases)
    X_test, y_test = _build_rows(test_cases)

    if len(set(y_train)) < 2 or len(set(y_test)) < 2:
        return {
            "status": "insufficient_data",
            "reason": "Chronological train/test split does not contain both classes.",
        }

    candidates = {
        "LogisticRegression": Pipeline(
            steps=[
                (
                    "prep",
                    ColumnTransformer(
                        transformers=[
                            ("num", StandardScaler(), NUMERIC_FEATURES),
                            (
                                "cat",
                                OneHotEncoder(handle_unknown="ignore", sparse_output=False),
                                CATEGORICAL_FEATURES,
                            ),
                        ]
                    ),
                ),
                (
                    "model",
                    LogisticRegression(
                        max_iter=500, class_weight="balanced", random_state=random_state
                    ),
                ),
            ]
        ),
        "RandomForestClassifier": Pipeline(
            steps=[
                (
                    "prep",
                    ColumnTransformer(
                        transformers=[
                            ("num", "passthrough", NUMERIC_FEATURES),
                            (
                                "cat",
                                OneHotEncoder(handle_unknown="ignore", sparse_output=False),
                                CATEGORICAL_FEATURES,
                            ),
                        ]
                    ),
                ),
                (
                    "model",
                    RandomForestClassifier(
                        n_estimators=100,
                        class_weight="balanced",
                        random_state=random_state,
                    ),
                ),
            ]
        ),
    }

    comparison = []
    best_name = None
    best_pipeline = None
    best_metrics = None
    best_pr_auc = -1.0

    for name, pipe in candidates.items():
        pipe.fit(X_train, y_train)
        y_pred = pipe.predict(X_test)
        y_prob = pipe.predict_proba(X_test)[:, 1]
        pr_auc = float(average_precision_score(y_test, y_prob))
        roc_auc = float(roc_auc_score(y_test, y_prob))
        prec = float(precision_score(y_test, y_pred, zero_division=0))
        rec = float(recall_score(y_test, y_pred, zero_division=0))
        f1 = float(f1_score(y_test, y_pred, zero_division=0))
        cm = confusion_matrix(y_test, y_pred, labels=[0, 1]).tolist()

        comparison.append(
            {
                "model": name,
                "precision": round(prec, 4),
                "recall": round(rec, 4),
                "f1": round(f1, 4),
                "roc_auc": round(roc_auc, 4),
                "pr_auc": round(pr_auc, 4),
            }
        )
        if pr_auc > best_pr_auc:
            best_pr_auc = pr_auc
            best_name = name
            best_pipeline = pipe
            best_metrics = {
                "train_cases": len(train_cases),
                "test_cases": len(test_cases),
                "test_prefixes": len(X_test),
                "baseline_breach_rate": round(float(np.mean(y_train)), 4),
                "precision": round(prec, 4),
                "recall": round(rec, 4),
                "f1": round(f1, 4),
                "roc_auc": round(roc_auc, 4),
                "pr_auc": round(pr_auc, 4),
                "confusion_matrix": cm,
                "labels": ["Within SLA (0)", "SLA Breach (1)"],
            }

    best_metrics["model_comparison"] = comparison
    return {
        "status": "completed",
        "algorithm": best_name,
        "pipeline": best_pipeline,
        "feature_schema": {
            "numeric": NUMERIC_FEATURES,
            "categorical": CATEGORICAL_FEATURES,
        },
        "metrics": best_metrics,
    }
