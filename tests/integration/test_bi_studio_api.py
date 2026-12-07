import io


def test_bi_studio_end_to_end_workflow(client):
    client.post(
        "/api/v1/auth/register",
        json={"email": "biuser@example.com", "password": "password123", "display_name": "BI Analyst"},
    )
    ws_id = client.post("/api/v1/workspaces", json={"name": "BI WS"}).get_json()["data"]["id"]
    pid = client.post(f"/api/v1/workspaces/{ws_id}/projects", json={"name": "Retail BI"}).get_json()["data"]["id"]

    # 1. Import general BI CSV (no event-log columns required)
    sales_csv = (
        b"OrderID,Region,Category,Sales,Profit,OrderDate\n"
        b"O1,East,Tech,500,120,2025-01-05\n"
        b"O2,West,Office,200,40,2025-01-12\n"
        b"O3,East,Tech,300,80,2025-02-10\n"
        b"O3,East,Tech,300,80,2025-02-10\n"
    )
    up = client.post(
        f"/api/v1/bi/projects/{pid}/datasets/import",
        data={"name": "superstore_sales", "file": (io.BytesIO(sales_csv), "superstore_sales.csv")},
        content_type="multipart/form-data",
    )
    assert up.status_code == 201
    did = up.get_json()["data"]["id"]
    assert up.get_json()["data"]["row_count"] == 4

    # 2. Power Query transformation (dedup -> 3 rows)
    tr = client.post(
        "/api/v1/bi/transformations/apply",
        json={"bi_dataset_id": did, "steps": [{"op": "remove_duplicates", "params": {"columns": ["OrderID"]}}]},
    )
    assert tr.status_code == 200
    assert tr.get_json()["data"]["row_count"] == 3

    # 3. IQ Expression Measure
    meas = client.post(
        f"/api/v1/bi/projects/{pid}/measures",
        json={"bi_dataset_id": did, "name": "ProfitMargin", "expression": "DIVIDE(SUM([Profit]), SUM([Sales]), 0)"},
    )
    assert meas.status_code == 201

    # 4. Chart Query & Recommendations
    cq = client.post(
        "/api/v1/bi/charts/query",
        json={"bi_dataset_id": did, "config": {"chart_type": "column", "x_column": "Region", "y_column": "Sales", "aggregation": "sum"}},
    )
    assert cq.status_code == 200
    assert cq.get_json()["data"]["rows"][0]["value"] == 800.0

    # 5. DuckDB SQL Studio
    sql_res = client.post(
        f"/api/v1/bi/projects/{pid}/sql/execute",
        json={"sql": "SELECT Region, SUM(Sales) AS TotalSales FROM superstore_sales GROUP BY Region"},
    )
    assert sql_res.status_code == 200
    assert sql_res.get_json()["data"]["row_count"] == 2

    # 6. Advanced Analytics (Pareto)
    adv = client.post(
        f"/api/v1/bi/projects/{pid}/advanced-analytics",
        json={"bi_dataset_id": did, "analysis_type": "pareto", "category_column": "Category", "value_column": "Sales"},
    )
    assert adv.status_code == 200

    # 7. Create, Publish, Query & Export Dashboard (PDF + XLSX)
    dash = client.post(
        f"/api/v1/bi/projects/{pid}/dashboards",
        json={
            "title": "Retail Executive BI",
            "pages": [
                {
                    "title": "Sales",
                    "widgets": [
                        {
                            "widget_type": "chart",
                            "title": "Sales by Region",
                            "layout": {"x": 0, "y": 0, "w": 6, "h": 4},
                            "config": {"bi_dataset_id": did, "chart_type": "column", "x_column": "Region", "y_column": "Sales", "aggregation": "sum"},
                        }
                    ],
                }
            ],
        },
    )
    assert dash.status_code == 201
    dash_id = dash.get_json()["data"]["id"]

    pub = client.post(f"/api/v1/bi/dashboards/{dash_id}/publish", json={"sharing_scope": "workspace"})
    assert pub.status_code == 200
    assert pub.get_json()["data"]["is_published"] is True

    pdf_exp = client.post(f"/api/v1/bi/dashboards/{dash_id}/export", json={"format": "pdf"})
    assert pdf_exp.status_code == 200
    assert pdf_exp.data.startswith(b"%PDF-")

    xlsx_exp = client.post(f"/api/v1/bi/dashboards/{dash_id}/export", json={"format": "xlsx"})
    assert xlsx_exp.status_code == 200

    # 8. UI routes
    assert client.get(f"/projects/{pid}/bi").status_code == 200
    assert client.get(f"/projects/{pid}/bi/published/{dash_id}").status_code == 200
