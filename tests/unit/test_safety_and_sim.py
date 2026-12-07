from app.services.reporting import sanitize_spreadsheet_cell
from engines.simulation.simulator import run_what_if_simulation


def test_formula_injection_sanitization():
    assert sanitize_spreadsheet_cell("=CMD|'/C calc'!A0") == "'=CMD|'/C calc'!A0"
    assert sanitize_spreadsheet_cell("+1+1") == "'+1+1"
    assert sanitize_spreadsheet_cell("-1+1") == "'-1+1"
    assert sanitize_spreadsheet_cell("@SUM(A1:A2)") == "'@SUM(A1:A2)"
    assert sanitize_spreadsheet_cell("Normal Text") == "Normal Text"


def test_simulation_reproducibility_with_fixed_seed():
    graph = {
        "nodes": [{"id": "Start"}, {"id": "Process"}, {"id": "End"}],
        "edges": [
            {"source": "Start", "target": "Process", "median_gap_seconds": 3600},
            {"source": "Process", "target": "End", "median_gap_seconds": 7200},
        ],
    }
    kpis = {"throughput_per_day": 24.0, "sla_seconds": 36000}
    params = {"base_capacity": 2, "service_time_multiplier": 0.7, "horizon_hours": 48}

    res1 = run_what_if_simulation(graph, kpis, params, seed=42, replications=5)
    res2 = run_what_if_simulation(graph, kpis, params, seed=42, replications=5)
    assert res1["baseline"] == res2["baseline"]
    assert res1["scenario"] == res2["scenario"]
