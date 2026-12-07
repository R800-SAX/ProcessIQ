def test_workspace_dashboard_global_pages_and_rename_delete(client):
    # Split-screen auth pages
    assert client.get("/login").status_code == 200
    assert client.get("/register").status_code == 200

    client.post(
        "/api/v1/auth/register",
        json={
            "email": "dashui@example.com",
            "password": "password123",
            "display_name": "Dash Lead",
        },
    )
    ws_id = client.post("/api/v1/workspaces", json={"name": "Alpha Ops"}).get_json()["data"]["id"]
    client.post(
        f"/api/v1/workspaces/{ws_id}/projects",
        json={"name": "Alpha Flow", "industry": "ecommerce"},
    )

    # Workspace Home Dashboard & all global sidebar routes
    home = client.get("/workspaces")
    assert home.status_code == 200
    assert b"Welcome back, Dash Lead" in home.data
    assert b"Alpha Ops" in home.data
    assert b"Alpha Flow" in home.data

    for path in ["/projects", "/datasets", "/analytics", "/reports", "/settings", "/help"]:
        assert client.get(path).status_code == 200

    # Workspace detail page
    detail = client.get(f"/workspaces/{ws_id}")
    assert detail.status_code == 200
    assert b"Alpha Flow" in detail.data

    # Rename workspace
    ren = client.patch(f"/api/v1/workspaces/{ws_id}", json={"name": "Alpha Ops Renamed"})
    assert ren.status_code == 200
    assert ren.get_json()["data"]["name"] == "Alpha Ops Renamed"

    # Delete workspace
    dele = client.delete(f"/api/v1/workspaces/{ws_id}")
    assert dele.status_code == 200
    assert client.get(f"/api/v1/workspaces/{ws_id}/projects").status_code == 403
