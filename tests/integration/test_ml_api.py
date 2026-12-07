def test_ml_anomaly_and_remaining_time_training_and_predict(client):
    client.post(
        "/api/v1/auth/register",
        json={
            "email": "ml@example.com",
            "password": "password123",
            "display_name": "ML User",
        },
    )
    ws_id = client.post("/api/v1/workspaces", json={"name": "ML WS"}).get_json()["data"]["id"]
    pid = client.post(
        f"/api/v1/workspaces/{ws_id}/projects",
        json={"name": "ML Project", "industry": "ecommerce"},
    ).get_json()["data"]["id"]

    demo = client.post(f"/api/v1/projects/{pid}/demo", json={"domain": "ecommerce"})
    dv_id = demo.get_json()["data"]["dataset_version_id"]

    # Anomaly detection
    anom = client.post(
        f"/api/v1/projects/{pid}/models/train",
        json={"dataset_version_id": dv_id, "model_type": "anomaly_detection"},
    )
    assert anom.status_code == 201
    anom_id = anom.get_json()["data"]["model_run_id"]
    anom_res = client.get(f"/api/v1/models/{anom_id}/anomalies").get_json()["data"]
    assert anom_res["status"] == "completed"
    assert len(anom_res["anomalies"]) > 0

    # Remaining-time regression (ecommerce demo has 162+ completed cases >= 100)
    rt = client.post(
        f"/api/v1/projects/{pid}/models/train",
        json={"dataset_version_id": dv_id, "model_type": "remaining_time"},
    )
    assert rt.status_code == 201
    rt_data = rt.get_json()["data"]
    assert rt_data["status"] == "completed"
    rt_id = rt_data["model_run_id"]

    pred = client.post(
        f"/api/v1/models/{rt_id}/predict",
        json={
            "prefix_events": [
                {"activity": "Order Placed", "event_at": "2026-01-10T09:00:00+00:00"},
                {"activity": "Payment Verified", "event_at": "2026-01-10T09:30:00+00:00"},
            ]
        },
    )
    assert pred.status_code == 200
    p_data = pred.get_json()["data"]
    assert p_data["predicted_remaining_seconds"] >= 0

    assert client.get(f"/projects/{pid}/anomalies").status_code == 200
    assert client.get(f"/projects/{pid}/predictions").status_code == 200
