import os


def test_ecommerce_csv_5224_events_charts_and_isolation(client):
    csv_path = os.path.join(os.getcwd(), "ecommerce.csv")
    assert os.path.exists(csv_path), "ecommerce.csv must exist in project root"

    client.post(
        "/api/v1/auth/register",
        json={
            "email": "charts@example.com",
            "password": "password123",
            "display_name": "Charts User",
        },
    )
    ws_id = client.post("/api/v1/workspaces", json={"name": "Charts WS"}).get_json()[
        "data"
    ]["id"]
    pid = client.post(
        f"/api/v1/workspaces/{ws_id}/projects",
        json={"name": "Ecommerce Analysis", "industry": "ecommerce", "sla_seconds": 86400},
    ).get_json()["data"]["id"]

    # Load synthetic demo (1,030 events) AND upload ecommerce.csv (5,224 events)
    demo = client.post(f"/api/v1/projects/{pid}/demo", json={"domain": "ecommerce"})
    assert demo.status_code == 201
    demo_dv = demo.get_json()["data"]["dataset_version_id"]

    with open(csv_path, "rb") as f:
        up = client.post(
            f"/api/v1/projects/{pid}/datasets",
            data={"name": "ecommerce.csv", "file": (f, "ecommerce.csv")},
            content_type="multipart/form-data",
        )
    assert up.status_code == 201
    eco_dv = up.get_json()["data"]["dataset_version_id"]

    val = client.post(
        f"/api/v1/datasets/{eco_dv}/validate",
        json={
            "mapping": {
                "case_id": "case_id",
                "activity": "activity",
                "timestamp": "timestamp",
                "resource": "resource",
                "cost": "cost",
                "case_status": "status",
            }
        },
    )
    assert val.status_code == 200
    assert val.get_json()["data"]["error_count"] == 0

    com = client.post(f"/api/v1/datasets/{eco_dv}/commit")
    assert com.status_code == 200
    assert com.get_json()["data"]["events_committed"] == 5224
    assert com.get_json()["data"]["cases_committed"] == 1000

    # Verify independent dataset selection (never combines datasets)
    eco_charts = client.get(
        f"/api/v1/projects/{pid}/charts?dataset_version_id={eco_dv}"
    ).get_json()["data"]
    assert eco_charts["committed_event_count"] == 5224
    assert eco_charts["filtered_event_count"] == 5224
    assert eco_charts["filtered_case_count"] == 1000
    assert len(eco_charts["performance"]["activities"]) > 0
    assert len(eco_charts["kpis"]["cycle_time_histogram"]["counts"]) > 0

    demo_charts = client.get(
        f"/api/v1/projects/{pid}/charts?dataset_version_id={demo_dv}"
    ).get_json()["data"]
    assert demo_charts["committed_event_count"] != 5224
    assert demo_charts["filtered_case_count"] == 180

    # Verify date filter narrows events dynamically
    min_d = eco_charts["date_bounds"]["min_date"]
    filtered_charts = client.get(
        f"/api/v1/projects/{pid}/charts?dataset_version_id={eco_dv}&from={min_d}&to={min_d}"
    ).get_json()["data"]
    assert 0 < filtered_charts["filtered_event_count"] < 5224

    # Train ML models on ecommerce.csv (anomaly, remaining_time, sla_classification)
    anom = client.post(
        f"/api/v1/projects/{pid}/models/train",
        json={"dataset_version_id": eco_dv, "model_type": "anomaly_detection"},
    )
    assert anom.status_code == 201
    assert anom.get_json()["data"]["status"] == "completed"

    rt = client.post(
        f"/api/v1/projects/{pid}/models/train",
        json={"dataset_version_id": eco_dv, "model_type": "remaining_time"},
    )
    assert rt.status_code == 201
    assert rt.get_json()["data"]["status"] == "completed"

    sla = client.post(
        f"/api/v1/projects/{pid}/models/train",
        json={"dataset_version_id": eco_dv, "model_type": "sla_classification"},
    )
    assert sla.status_code == 201
    sla_data = sla.get_json()["data"]
    assert sla_data["status"] == "completed"
    assert len(sla_data["metrics"]["confusion_matrix"]) == 2

    # Verify all UI pages render with ?dv=eco_dv and show 5,224 events
    for path in [
        f"/projects/{pid}?dv={eco_dv}",
        f"/projects/{pid}/performance?dv={eco_dv}",
        f"/projects/{pid}/explorer?dv={eco_dv}",
        f"/projects/{pid}/bottlenecks?dv={eco_dv}",
        f"/projects/{pid}/variants?dv={eco_dv}",
        f"/projects/{pid}/anomalies?dv={eco_dv}",
        f"/projects/{pid}/predictions?dv={eco_dv}",
    ]:
        resp = client.get(path)
        assert resp.status_code == 200
        assert b"5224" in resp.data
