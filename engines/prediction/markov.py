from collections import Counter, defaultdict

from sklearn.metrics import f1_score


def train_markov_next_activity(
    cases_meta: list[dict],
    cases_events: dict[str, list[dict]],
    min_cases: int = 50,
) -> dict:
    """
    Train a first-order Markov Chain next-activity predictor using chronological case split.
    """
    completed = [c for c in cases_meta if c["completed"] is True]
    target_cases = completed if completed else cases_meta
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
        case_records.append((evs[0]["event_at"], [e["activity"] for e in evs]))

    case_records.sort(key=lambda item: item[0])
    split_idx = int(len(case_records) * 0.8)
    train_cases = case_records[:split_idx]
    test_cases = case_records[split_idx:]

    if not train_cases or not test_cases:
        return {
            "status": "insufficient_data",
            "reason": "Insufficient multi-event cases for chronological split.",
        }

    trans_counts: defaultdict[str, Counter[str]] = defaultdict(Counter)
    global_counts: Counter[str] = Counter()
    for _, seq in train_cases:
        for i in range(len(seq) - 1):
            trans_counts[seq[i]][seq[i + 1]] += 1
            global_counts[seq[i + 1]] += 1

    # Convert to probability distributions
    transition_probs: dict[str, list[dict]] = {}
    for src, counter in trans_counts.items():
        total = sum(counter.values())
        transition_probs[src] = [
            {"activity": act, "probability": round(cnt / total, 4)}
            for act, cnt in counter.most_common()
        ]

    global_total = sum(global_counts.values()) or 1
    fallback_top = [
        {"activity": act, "probability": round(cnt / global_total, 4)}
        for act, cnt in global_counts.most_common(3)
    ]

    # Evaluate on held-out test set
    y_true = []
    y_pred = []
    top3_hits = 0
    for _, seq in test_cases:
        for i in range(len(seq) - 1):
            curr_act = seq[i]
            actual_next = seq[i + 1]
            candidates = transition_probs.get(curr_act, fallback_top)
            pred_top1 = candidates[0]["activity"] if candidates else curr_act
            pred_top3 = [c["activity"] for c in candidates[:3]]
            y_true.append(actual_next)
            y_pred.append(pred_top1)
            if actual_next in pred_top3:
                top3_hits += 1

    top1_acc = sum(1 for a, b in zip(y_true, y_pred) if a == b) / max(len(y_true), 1)
    top3_acc = top3_hits / max(len(y_true), 1)
    macro_f1 = float(f1_score(y_true, y_pred, average="macro", zero_division=0))

    model_artifact = {
        "transition_probs": transition_probs,
        "fallback_top": fallback_top,
    }

    return {
        "status": "completed",
        "algorithm": "MarkovChain",
        "artifact": model_artifact,
        "metrics": {
            "train_cases": len(train_cases),
            "test_cases": len(test_cases),
            "test_transitions": len(y_true),
            "top1_accuracy": round(float(top1_acc), 4),
            "top3_accuracy": round(float(top3_acc), 4),
            "macro_f1": round(macro_f1, 4),
        },
    }


def predict_next_activity(artifact: dict, current_activity: str) -> list[dict]:
    """Return top-3 predicted next activities with probabilities."""
    probs = artifact.get("transition_probs", {})
    return probs.get(current_activity, artifact.get("fallback_top", []))[:3]
