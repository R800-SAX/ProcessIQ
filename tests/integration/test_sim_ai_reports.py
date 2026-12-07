def test_simulation_ai_and_reports_end_to_end(client):
    client.post(
        "/api/v1/auth/register",
        json={
            "email": "ops@example.com",
            "password": "password123",
            "display_name": "Ops Lead",
        },
    )
    ws_id = client.post("/api/v1/workspaces", json={"name": "Sim WS"}).get_json()["data"]["id"]
    pid = client.post(
        f"/api/v1/workspaces/{ws_id}/projects",
        json={"name": "Sim Project", "industry": "ecommerce"},
    ).get_json()["data"]["id"]

    demo = client.post(f"/api/v1/projects/{pid}/demo", json={"domain": "ecommerce"})
    dv_id = demo.get_json()["data"]["dataset_version_id"]

    run_res = client.post(
        f"/api/v1/projects/{pid}/analyses",
        json={"dataset_version_id": dv_id},
    )
    aid = run_res.get_json()["data"]["analysis_run_id"]

    # Phase 7: Simulation
    scen = client.post(
        f"/api/v1/projects/{pid}/scenarios",
        json={
            "analysis_run_id": aid,
            "name": "Speedup",
            "parameters": {"base_capacity": 3, "service_time_multiplier": 0.75},
        },
    )
    assert scen.status_code == 201
    sid = scen.get_json()["data"]["id"]

    sim = client.post(
        f"/api/v1/scenarios/{sid}/run", json={"seed": 42, "replications": 10}
    )
    assert sim.status_code == 201
    sim_data = sim.get_json()["data"]
    assert sim_data["status"] == "completed"
    assert "baseline" in sim_data and "scenario" in sim_data

    # Phase 8: Recommendations & AI Fallback
    recs = client.get(f"/api/v1/analyses/{aid}/recommendations")
    assert recs.status_code == 200
    assert len(recs.get_json()["data"]) >= 1

    ai = client.post(
        f"/api/v1/projects/{pid}/ai/chat",
        json={"question": "What are the top bottlenecks?"},
    )
    assert ai.status_code == 200
    ai_data = ai.get_json()["data"]
    assert ai_data["mode"] == "deterministic_fallback"
    assert len(ai_data["cited_evidence_ids"]) >= 1

    # Phase 9: PDF, CSV, XLSX Reports
    for fmt in ("pdf", "csv", "xlsx"):
        rep = client.post(
            f"/api/v1/projects/{pid}/reports",
            json={"analysis_run_id": aid, "format": fmt},
        )
        assert rep.status_code == 201
        dl_url = rep.get_json()["data"]["download_url"]
        dl = client.get(dl_url)
        assert dl.status_code == 200
        assert len(dl.data) > 0

    # UI pages
    for path in [
        f"/projects/{pid}/simulation",
        f"/projects/{pid}/ai",
        f"/projects/{pid}/reports",
    ]:
        assert client.get(path).status_code == 200
