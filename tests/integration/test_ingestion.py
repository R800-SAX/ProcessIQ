import io


def _setup_project(client):
    client.post(
        "/api/v1/auth/register",
        json={
            "email": "ingester@example.com",
            "password": "password123",
            "display_name": "Ingester",
        },
    )
    ws_id = client.post("/api/v1/workspaces", json={"name": "Ingest WS"}).get_json()[
        "data"
    ]["id"]
    proj_id = client.post(
        f"/api/v1/workspaces/{ws_id}/projects",
        json={"name": "Ingest Project", "industry": "ecommerce"},
    ).get_json()["data"]["id"]
    return ws_id, proj_id


def test_csv_upload_validate_preview_commit_and_delete(client):
    _, pid = _setup_project(client)

    csv_content = (
        b"order_id,step_name,event_time,agent,amount\n"
        b"C1,Start,2026-01-01T10:00:00,Alice,10.0\n"
        b"C1,Approve,2026-01-01T10:00:00,Bob,5.0\n"
        b"C1,End,2026-01-01T12:00:00,Alice,0.0\n"
        b"C2,Start,2026-01-02T09:00:00,Carol,10.0\n"
    )

    up = client.post(
        f"/api/v1/projects/{pid}/datasets",
        data={"name": "Orders Log", "file": (io.BytesIO(csv_content), "orders.csv")},
        content_type="multipart/form-data",
    )
    assert up.status_code == 201
    up_data = up.get_json()["data"]
    vid = up_data["dataset_version_id"]
    did = up_data["dataset_id"]

    # Preview
    prev = client.get(f"/api/v1/datasets/{vid}/preview")
    assert prev.status_code == 200
    assert prev.get_json()["data"]["total_rows"] == 4

    # Cannot commit before validation
    assert client.post(f"/api/v1/datasets/{vid}/commit").status_code == 409

    # Validate with mapping + tied timestamp warning
    val = client.post(
        f"/api/v1/datasets/{vid}/validate",
        json={
            "mapping": {
                "case_id": "order_id",
                "activity": "step_name",
                "timestamp": "event_time",
                "resource": "agent",
                "cost": "amount",
            },
            "timezone": "UTC",
            "completion_rule": {"terminal_activities": ["End"]},
        },
    )
    assert val.status_code == 200
    val_data = val.get_json()["data"]
    assert val_data["status"] == "validated"
    assert val_data["error_count"] == 0
    assert val_data["warning_count"] >= 1  # TIED_TIMESTAMP

    # Commit
    com = client.post(f"/api/v1/datasets/{vid}/commit")
    assert com.status_code == 200
    com_data = com.get_json()["data"]
    assert com_data["cases_committed"] == 2
    assert com_data["events_committed"] == 4

    # Delete committed dataset requires confirmation (409 without, 200 with confirm=true)
    assert client.delete(f"/api/v1/datasets/{did}").status_code == 409
    dele = client.delete(f"/api/v1/datasets/{did}?confirm=true")
    assert dele.status_code == 200


def test_load_demo_dataset_and_data_ui(client):
    _, pid = _setup_project(client)

    demo = client.post(f"/api/v1/projects/{pid}/demo", json={"domain": "ecommerce"})
    assert demo.status_code == 201
    d_data = demo.get_json()["data"]
    assert d_data["is_synthetic"] is True
    assert d_data["cases_committed"] == 180

    ui = client.get(f"/projects/{pid}/data")
    assert ui.status_code == 200
    assert b"Synthetic E-Commerce Order Fulfillment" in ui.data


def test_validation_catches_malformed_dates_and_missing_case_id(client):
    _, pid = _setup_project(client)
    bad_csv = (
        b"case_id,activity,timestamp\n"
        b",Start,2026-01-01T10:00:00\n"
        b"C2,Start,not-a-date\n"
    )

    up = client.post(
        f"/api/v1/projects/{pid}/datasets",
        data={"file": (io.BytesIO(bad_csv), "bad.csv")},
        content_type="multipart/form-data",
    )
    vid = up.get_json()["data"]["dataset_version_id"]

    val = client.post(
        f"/api/v1/datasets/{vid}/validate",
        json={
            "mapping": {
                "case_id": "case_id",
                "activity": "activity",
                "timestamp": "timestamp",
            }
        },
    )
    assert val.status_code == 200
    v_data = val.get_json()["data"]
    assert v_data["status"] == "failed"
    assert v_data["error_count"] == 2
