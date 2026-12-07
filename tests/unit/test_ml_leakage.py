from datetime import UTC, datetime, timedelta

from engines.prediction.remaining_time import extract_prefix_features


def test_prefix_features_do_not_leak_future_events():
    t0 = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
    prefix = [
        {"activity": "Start", "event_at": t0, "source_row": 1},
        {"activity": "Check", "event_at": t0 + timedelta(hours=2), "source_row": 2},
    ]
    feat = extract_prefix_features(prefix)
    assert feat["elapsed_seconds"] == 7200.0
    assert feat["event_count"] == 2
    assert feat["current_activity"] == "Check"
    assert feat["previous_activity"] == "Start"
    assert "final_duration" not in feat
    assert "case_id" not in feat
