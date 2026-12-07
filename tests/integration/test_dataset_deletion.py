import os

from app.services.ingestion import resolve_storage_path


def test_dataset_deletion_failed_committed_synthetic_and_auth(app, client):
    client.post(
        "/api/v1/auth/register",
        json={
            "email": "delowner@example.com",
            "password": "password123",
            "display_name": "Delete Owner",
        },
    )
    ws_id = client.post("/api/v1/workspaces", json={"name": "Del WS"}).get_json()["data"]["id"]
    pid = client.post(
        f"/api/v1/workspaces/{ws_id}/projects",
        json={"name": "Del Project", "industry": "ecommerce"},
    ).get_json()["data"]["id"]

    # 1. Failed dataset: ground_truth.csv (fails validation because it has no activity/timestamp)
    gt_path = os.path.join(os.getcwd(), "ground_truth.csv")
    assert os.path.exists(gt_path)
    with open(gt_path, "rb") as f:
        up_gt = client.post(
            f"/api/v1/projects/{pid}/datasets",
            data={"name": "ground_truth.csv", "file": (f, "ground_truth.csv")},
            content_type="multipart/form-data",
        )
    assert up_gt.status_code == 201
    gt_did = up_gt.get_json()["data"]["dataset_id"]
    gt_vid = up_gt.get_json()["data"]["dataset_version_id"]
    val_gt = client.post(
        f"/api/v1/datasets/{gt_vid}/validate",
        json={"mapping": {"case_id": "case_id", "activity": "missing", "timestamp": "missing"}},
    )
    assert val_gt.get_json()["data"]["status"] == "failed"

    # Data Manager UI renders Delete button and modal
    ui = client.get(f"/projects/{pid}/data")
    assert ui.status_code == 200
    assert b"delete-ds-btn" in ui.data
    assert b"deleteDatasetModal" in ui.data

    # Delete failed dataset directly (no dependencies -> 200 without confirm)
    del_gt = client.delete(f"/api/v1/datasets/{gt_did}")
    assert del_gt.status_code == 200
    assert b"ground_truth.csv" not in client.get(f"/projects/{pid}/data").data

    # 2. Committed dataset with dependencies: ecommerce.csv
    eco_path = os.path.join(os.getcwd(), "ecommerce.csv")
    with open(eco_path, "rb") as f:
        up_eco = client.post(
            f"/api/v1/projects/{pid}/datasets",
            data={"name": "ecommerce.csv", "file": (f, "ecommerce.csv")},
            content_type="multipart/form-data",
        )
    eco_did = up_eco.get_json()["data"]["dataset_id"]
    eco_vid = up_eco.get_json()["data"]["dataset_version_id"]
    mapping = up_eco.get_json()["data"]["mapping"]
    client.post(f"/api/v1/datasets/{eco_vid}/validate", json={"mapping": mapping})
    client.post(f"/api/v1/datasets/{eco_vid}/commit")

    # Add dependent analysis, ML model, and PDF report
    ar = client.post(
        f"/api/v1/projects/{pid}/analyses", json={"dataset_version_id": eco_vid}
    ).get_json()["data"]["analysis_run_id"]
    client.post(
        f"/api/v1/projects/{pid}/models/train",
        json={"dataset_version_id": eco_vid, "model_type": "anomaly_detection"},
    )
    client.post(
        f"/api/v1/projects/{pid}/reports",
        json={"analysis_run_id": ar, "format": "pdf"},
    )

    # 3. Also load synthetic demo dataset (to ensure deleting ecommerce doesn't touch it)
    demo = client.post(f"/api/v1/projects/{pid}/demo", json={"domain": "ecommerce"})
    demo_did = demo.get_json()["data"]["dataset_id"]

    # Check dependencies endpoint
    deps = client.get(f"/api/v1/datasets/{eco_did}/dependencies").get_json()["data"]["dependencies"]
    assert deps["cases"] == 1000
    assert deps["events"] == 5224
    assert deps["analyses"] == 1
    assert deps["models"] == 1
    assert deps["reports"] == 1
    assert deps["has_dependencies"] is True

    # Unconfirmed DELETE returns 409 Conflict
    blocked = client.delete(f"/api/v1/datasets/{eco_did}")
    assert blocked.status_code == 409
    assert blocked.get_json()["error"]["code"] == "HAS_DEPENDENCIES"

    # Unauthorized outsider gets 403
    client.post("/api/v1/auth/logout")
    assert client.delete(f"/api/v1/datasets/{eco_did}?confirm=true").status_code == 401
    client.post(
        "/api/v1/auth/register",
        json={"email": "outsider_del@example.com", "password": "password123", "display_name": "Outsider"},
    )
    assert client.delete(f"/api/v1/datasets/{eco_did}?confirm=true").status_code == 403

    # Owner deletes ecommerce.csv with ?confirm=true
    client.post("/api/v1/auth/logout")
    client.post("/api/v1/auth/login", json={"email": "delowner@example.com", "password": "password123"})

    with app.app_context():
        from app.extensions import db
        from app.models.ingestion import DatasetVersion

        eco_storage = db.session.get(DatasetVersion, eco_vid).storage_key
        eco_file_path = resolve_storage_path(eco_storage)
        assert os.path.exists(eco_file_path)

    ok_del = client.delete(f"/api/v1/datasets/{eco_did}?confirm=true")
    assert ok_del.status_code == 200
    assert not os.path.exists(eco_file_path)
    assert client.delete(f"/api/v1/datasets/{eco_did}?confirm=true").status_code == 404

    # Synthetic demo dataset still exists & can be deleted cleanly
    assert client.get(f"/api/v1/datasets/{demo_did}/dependencies").status_code == 200
    assert client.delete(f"/api/v1/datasets/{demo_did}?confirm=true").status_code == 200
