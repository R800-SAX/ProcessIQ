def _register(client, email, password="password123", display_name="Test User"):
    return client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "display_name": display_name},
    )


def test_register_login_me_logout(client):
    res = _register(client, "alice@example.com", display_name="Alice")
    assert res.status_code == 201
    assert res.get_json()["data"]["email"] == "alice@example.com"

    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.get_json()["data"]["display_name"] == "Alice"

    dup = _register(client, "ALICE@example.com")
    assert dup.status_code == 409

    out = client.post("/api/v1/auth/logout")
    assert out.status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401

    bad = client.post(
        "/api/v1/auth/login",
        json={"email": "alice@example.com", "password": "wrong"},
    )
    assert bad.status_code == 401

    ok = client.post(
        "/api/v1/auth/login",
        json={"email": "alice@example.com", "password": "password123"},
    )
    assert ok.status_code == 200


def test_workspace_project_crud_and_tenant_isolation(app, client):
    _register(client, "owner@example.com", display_name="Owner")
    ws_res = client.post("/api/v1/workspaces", json={"name": "Acme Ops"})
    assert ws_res.status_code == 201
    ws_id = ws_res.get_json()["data"]["id"]

    proj_res = client.post(
        f"/api/v1/workspaces/{ws_id}/projects",
        json={"name": "Order to Cash", "industry": "ecommerce", "sla_seconds": 86400},
    )
    assert proj_res.status_code == 201
    proj_id = proj_res.get_json()["data"]["id"]

    client.post("/api/v1/auth/logout")

    # Second user in a separate tenant must not see or modify Acme Ops
    _register(client, "outsider@example.com", display_name="Outsider")
    assert client.get(f"/api/v1/workspaces/{ws_id}/projects").status_code == 403
    assert client.get(f"/api/v1/projects/{proj_id}").status_code == 403
    assert (
        client.patch(f"/api/v1/projects/{proj_id}", json={"name": "Hacked"}).status_code
        == 403
    )


def test_member_roles_and_last_owner_protection(client):
    _register(client, "owner@example.com", display_name="Owner")
    ws_id = client.post("/api/v1/workspaces", json={"name": "Team WS"}).get_json()["data"]["id"]
    owner_id = client.get("/api/v1/auth/me").get_json()["data"]["id"]
    client.post("/api/v1/auth/logout")

    _register(client, "viewer@example.com", display_name="Viewer")
    viewer_id = client.get("/api/v1/auth/me").get_json()["data"]["id"]
    client.post("/api/v1/auth/logout")

    client.post(
        "/api/v1/auth/login",
        json={"email": "owner@example.com", "password": "password123"},
    )
    add_res = client.post(
        f"/api/v1/workspaces/{ws_id}/members",
        json={"email": "viewer@example.com", "role": "viewer"},
    )
    assert add_res.status_code == 201

    # Cannot remove last owner
    del_owner = client.delete(f"/api/v1/workspaces/{ws_id}/members/{owner_id}")
    assert del_owner.status_code == 409

    # Viewer cannot create projects
    client.post("/api/v1/auth/logout")
    client.post(
        "/api/v1/auth/login",
        json={"email": "viewer@example.com", "password": "password123"},
    )
    assert (
        client.post(
            f"/api/v1/workspaces/{ws_id}/projects", json={"name": "Blocked"}
        ).status_code
        == 403
    )
    assert viewer_id


def test_phase2_ui_flows(client):
    # Unauthenticated redirect to login
    assert client.get("/workspaces").status_code == 302

    # Register via UI form
    reg = client.post(
        "/register",
        data={
            "display_name": "UI Owner",
            "email": "ui_owner@example.com",
            "password": "password123",
        },
        follow_redirects=True,
    )
    assert reg.status_code == 200
    assert b"Workspaces" in reg.data

    # Create workspace via UI form
    ws_resp = client.post(
        "/workspaces", data={"name": "UI Workspace"}, follow_redirects=True
    )
    assert ws_resp.status_code == 200
    assert b"UI Workspace" in ws_resp.data

    ws_id = client.get("/api/v1/workspaces").get_json()["data"][0]["id"]
    detail = client.get(f"/workspaces/{ws_id}")
    assert detail.status_code == 200
    assert b"Create Project" in detail.data

    # Create project via UI form
    proj_resp = client.post(
        f"/workspaces/{ws_id}/projects",
        data={"name": "Admissions Flow", "industry": "admissions", "sla_hours": "48"},
        follow_redirects=True,
    )
    assert proj_resp.status_code == 200
    assert b"Admissions Flow" in proj_resp.data

    proj_id = (
        client.get(f"/api/v1/workspaces/{ws_id}/projects").get_json()["data"][0]["id"]
    )
    shell = client.get(f"/projects/{proj_id}")
    assert shell.status_code == 200
    assert b"Admissions Flow" in shell.data
    assert b"Process Explorer" in shell.data
