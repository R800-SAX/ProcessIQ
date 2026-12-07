import io
import os

from openpyxl import load_workbook


def test_executive_pdf_excel_csv_reports_with_ecommerce_5224(client):
    csv_path = os.path.join(os.getcwd(), "ecommerce.csv")
    assert os.path.exists(csv_path)

    client.post(
        "/api/v1/auth/register",
        json={
            "email": "execrep@example.com",
            "password": "password123",
            "display_name": "Exec User",
        },
    )
    ws_id = client.post("/api/v1/workspaces", json={"name": "Exec WS"}).get_json()["data"]["id"]
    pid = client.post(
        f"/api/v1/workspaces/{ws_id}/projects",
        json={"name": "E-Commerce BI", "industry": "ecommerce"},
    ).get_json()["data"]["id"]

    with open(csv_path, "rb") as f:
        up = client.post(
            f"/api/v1/projects/{pid}/datasets",
            data={"name": "ecommerce.csv", "file": (f, "ecommerce.csv")},
            content_type="multipart/form-data",
        )
    vid = up.get_json()["data"]["dataset_version_id"]
    mapping = up.get_json()["data"]["mapping"]
    client.post(f"/api/v1/datasets/{vid}/validate", json={"mapping": mapping})
    com = client.post(f"/api/v1/datasets/{vid}/commit").get_json()["data"]
    assert com["events_committed"] == 5224
    assert com["cases_committed"] == 1000

    # Train anomaly & remaining-time models so PDF/Excel include ML sections
    client.post(
        f"/api/v1/projects/{pid}/models/train",
        json={"dataset_version_id": vid, "model_type": "anomaly_detection"},
    )
    client.post(
        f"/api/v1/projects/{pid}/models/train",
        json={"dataset_version_id": vid, "model_type": "remaining_time"},
    )

    # Generate Complete BI PDF Report (auto-creates AnalysisRun from dataset_version_id)
    pdf_res = client.post(
        f"/api/v1/projects/{pid}/reports",
        json={
            "dataset_version_id": vid,
            "format": "pdf",
            "report_type": "complete_bi",
            "title": "E-Commerce Complete BI Report",
            "organization": "Acme Corp",
        },
    )
    assert pdf_res.status_code == 201
    pdf_data = pdf_res.get_json()["data"]
    assert pdf_data["metadata"]["event_count"] == 5224
    assert pdf_data["metadata"]["case_count"] == 1000
    assert pdf_data["metadata"]["generator_version"] == "2.0.0-platypus"
    assert pdf_data["metadata"]["file_size_bytes"] > 15000

    # Preview & Download PDF (verify no-cache headers, multi-page, and embedded charts)
    prev = client.get(pdf_data["preview_url"])
    assert prev.status_code == 200
    assert prev.data.startswith(b"%PDF-")
    assert "no-store" in prev.headers.get("Cache-Control", "")

    dl_pdf = client.get(pdf_data["download_url"])
    assert dl_pdf.status_code == 200
    assert dl_pdf.data.startswith(b"%PDF-")
    assert "no-store" in dl_pdf.headers.get("Cache-Control", "")
    assert dl_pdf.data.count(b"/Type /Page") >= 5
    assert b"/Subtype /Image" in dl_pdf.data

    # Generate Professional Multi-Sheet Excel Workbook
    xlsx_res = client.post(
        f"/api/v1/projects/{pid}/reports",
        json={
            "dataset_version_id": vid,
            "format": "xlsx",
            "report_type": "complete_bi",
        },
    )
    assert xlsx_res.status_code == 201
    xlsx_dl = client.get(xlsx_res.get_json()["data"]["download_url"])
    assert xlsx_dl.status_code == 200
    wb = load_workbook(io.BytesIO(xlsx_dl.data))
    assert "Executive Summary" in wb.sheetnames
    assert "KPI Dashboard" in wb.sheetnames
    assert "Bottlenecks" in wb.sheetnames
    assert "Case Analysis" in wb.sheetnames
    assert "Anomalies" in wb.sheetnames
    assert "Predictions" in wb.sheetnames

    # Verify Reports UI page & Report History
    assert client.get(f"/projects/{pid}/reports?dv={vid}").status_code == 200
    hist = client.get(f"/api/v1/projects/{pid}/reports").get_json()["data"]
    assert len(hist) == 2

    # Unauthorized user cannot access or delete report
    client.post("/api/v1/auth/logout")
    client.post(
        "/api/v1/auth/register",
        json={"email": "outsider_rep@example.com", "password": "password123", "display_name": "Outsider"},
    )
    assert client.get(pdf_data["download_url"]).status_code == 403
    assert client.delete(f"/api/v1/reports/{pdf_data['id']}").status_code == 403

    # Authorized owner can delete report
    client.post("/api/v1/auth/logout")
    client.post("/api/v1/auth/login", json={"email": "execrep@example.com", "password": "password123"})
    assert client.delete(f"/api/v1/reports/{pdf_data['id']}").status_code == 200
    assert client.get(f"/api/v1/reports/{pdf_data['id']}").status_code == 404
