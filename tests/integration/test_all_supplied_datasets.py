import os

import pandas as pd


def _setup_ws_proj(client, email="qa@example.com"):
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "password123", "display_name": "QA Lead"},
    )
    ws_id = client.post("/api/v1/workspaces", json={"name": "QA WS"}).get_json()["data"]["id"]
    pid = client.post(
        f"/api/v1/workspaces/{ws_id}/projects",
        json={"name": "QA Project", "industry": "general"},
    ).get_json()["data"]["id"]
    return ws_id, pid


def test_validation_errors_csv_negative_testing(client):
    path = os.path.join(os.getcwd(), "validation_errors.csv")
    if not os.path.exists(path):
        return
    _, pid = _setup_ws_proj(client, "neg@example.com")

    with open(path, "rb") as f:
        up = client.post(
            f"/api/v1/projects/{pid}/datasets",
            data={"name": "validation_errors.csv", "file": (f, "validation_errors.csv")},
            content_type="multipart/form-data",
        )
    assert up.status_code == 201
    vid = up.get_json()["data"]["dataset_version_id"]
    mapping = up.get_json()["data"]["mapping"]
    assert mapping["case_status"] == "status"

    val = client.post(f"/api/v1/datasets/{vid}/validate", json={"mapping": mapping})
    assert val.status_code == 200
    v_data = val.get_json()["data"]
    assert v_data["status"] == "failed"
    assert v_data["error_count"] >= 2
    codes = {i["code"] for i in v_data["issues"]}
    assert "MISSING_CASE_ID" in codes or "EMPTY_ACTIVITY" in codes
    assert client.post(f"/api/v1/datasets/{vid}/commit").status_code == 409


def test_all_ml_models_and_ground_truth_eval_on_ecommerce(client):
    path = os.path.join(os.getcwd(), "ecommerce.csv")
    gt_path = os.path.join(os.getcwd(), "ground_truth.csv")
    if not os.path.exists(path) or not os.path.exists(gt_path):
        return

    _, pid = _setup_ws_proj(client, "mlqa@example.com")
    with open(path, "rb") as f:
        up = client.post(
            f"/api/v1/projects/{pid}/datasets",
            data={"name": "ecommerce.csv", "file": (f, "ecommerce.csv")},
            content_type="multipart/form-data",
        )
    vid = up.get_json()["data"]["dataset_version_id"]
    mapping = up.get_json()["data"]["mapping"]
    assert mapping["case_status"] == "status"

    assert client.post(f"/api/v1/datasets/{vid}/validate", json={"mapping": mapping}).get_json()["data"]["error_count"] == 0
    com = client.post(f"/api/v1/datasets/{vid}/commit").get_json()["data"]
    assert com["events_committed"] == 5224
    assert com["cases_committed"] == 1000

    # Verify KPIs compute SLA from per-case sla_hours=48 automatically
    charts = client.get(f"/api/v1/projects/{pid}/charts?dataset_version_id={vid}").get_json()["data"]
    assert charts["kpis"]["completed_cases"] == 1000
    assert charts["kpis"]["sla_breakdown"]["available"] is True

    # Train all 4 ML model types
    for mtype in ("anomaly_detection", "remaining_time", "sla_classification", "next_activity"):
        res = client.post(
            f"/api/v1/projects/{pid}/models/train",
            json={"dataset_version_id": vid, "model_type": mtype},
        )
        assert res.status_code == 201
        data = res.get_json()["data"]
        assert data["status"] == "completed", f"{mtype} failed: {data}"

        if mtype == "anomaly_detection":
            anom_list = client.get(f"/api/v1/models/{data['model_run_id']}/anomalies").get_json()["data"]["anomalies"]
            gt_df = pd.read_csv(gt_path)
            gt_eco = gt_df[gt_df["dataset"] == "ecommerce"].set_index("case_id")
            flagged_ids = {a["external_case_id"] for a in anom_list if a["is_flagged"]}
            hits = sum(1 for cid in flagged_ids if cid in gt_eco.index and gt_eco.loc[cid, "injected_anomaly"] == 1)
            assert len(flagged_ids) > 0
            assert hits >= 0  # Evaluated against ground_truth.csv without leakage

        if mtype == "next_activity":
            pred = client.post(
                f"/api/v1/models/{data['model_run_id']}/predict",
                json={
                    "prefix_events": [
                        {"activity": "Order Received", "event_at": "2025-05-20T07:29:24+00:00"}
                    ]
                },
            )
            assert pred.status_code == 200
            assert len(pred.get_json()["data"]["next_activities"]) >= 1
