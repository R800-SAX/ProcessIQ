def test_full_demo_analysis_and_diagnostic_views(client):
    client.post(
        "/api/v1/auth/register",
        json={
            "email": "analyst@example.com",
            "password": "password123",
            "display_name": "Analyst",
        },
    )
    ws_id = client.post("/api/v1/workspaces", json={"name": "Ops WS"}).get_json()["data"]["id"]
    pid = client.post(
        f"/api/v1/workspaces/{ws_id}/projects",
        json={"name": "E-Commerce Ops", "industry": "ecommerce"},
    ).get_json()["data"]["id"]

    demo = client.post(f"/api/v1/projects/{pid}/demo", json={"domain": "ecommerce"})
    assert demo.status_code == 201
    dv_id = demo.get_json()["data"]["dataset_version_id"]

    run_res = client.post(
        f"/api/v1/projects/{pid}/analyses",
        json={"dataset_version_id": dv_id},
    )
    assert run_res.status_code == 202
    aid = run_res.get_json()["data"]["analysis_run_id"]
    jid = run_res.get_json()["data"]["job_id"]

    assert client.get(f"/api/v1/jobs/{jid}").get_json()["data"]["status"] == "completed"
    kpis = client.get(f"/api/v1/analyses/{aid}/kpis").get_json()["data"]
    assert kpis["total_cases"] == 180
    assert kpis["completed_cases"] > 0

    graph = client.get(f"/api/v1/analyses/{aid}/graph").get_json()["data"]
    assert len(graph["nodes"]) >= 5
    assert len(graph["edges"]) >= 5

    variants = client.get(f"/api/v1/analyses/{aid}/variants").get_json()["data"]
    assert len(variants["items"]) >= 1

    bn = client.get(f"/api/v1/analyses/{aid}/bottlenecks").get_json()["data"]
    assert len(bn["items"]) >= 1

    perf = client.get(f"/api/v1/analyses/{aid}/performance").get_json()["data"]
    assert len(perf["activities"]) >= 5

    conf = client.get(f"/api/v1/analyses/{aid}/conformance").get_json()["data"]
    assert conf["total_cases"] == 180

    cases = client.get(f"/api/v1/analyses/{aid}/cases").get_json()["data"]
    assert len(cases) > 0
    cid = cases[0]["id"]
    timeline = client.get(f"/api/v1/analyses/{aid}/cases/{cid}").get_json()["data"]
    assert len(timeline["events"]) > 0

    # Check UI pages render cleanly
    for path in [
        f"/projects/{pid}",
        f"/projects/{pid}/explorer",
        f"/projects/{pid}/variants",
        f"/projects/{pid}/performance",
        f"/projects/{pid}/bottlenecks",
        f"/projects/{pid}/conformance",
    ]:
        assert client.get(path).status_code == 200
