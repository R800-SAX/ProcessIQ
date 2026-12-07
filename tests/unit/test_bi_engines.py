import pandas as pd
import pytest

from engines.bi.chart_query import run_chart_query
from engines.bi.connectors import validate_safe_external_url
from engines.bi.iq_expressions import evaluate_expression, validate_expression
from engines.bi.semantic_model import build_validated_join, validate_relationship
from engines.bi.sql_studio import execute_isolated_sql
from engines.bi.transforms import apply_transformation_steps


def test_power_query_transformations():
    df = pd.DataFrame(
        [
            {"id": 1, "region": "East", "sales": 100, "date": "2025-01-10"},
            {"id": 1, "region": "East", "sales": 100, "date": "2025-01-10"},
            {"id": 2, "region": "West", "sales": 250, "date": "2025-02-15"},
        ]
    )
    out = apply_transformation_steps(
        df,
        [
            {"op": "remove_duplicates", "params": {"columns": ["id"]}},
            {"op": "date_extract", "params": {"column": "date", "part": "month", "new_column": "month"}},
            {"op": "conditional_column", "params": {"column": "sales", "operator": "gt", "value": 150, "new_column": "tier", "then_value": "High", "else_value": "Std"}},
        ],
    )
    assert len(out) == 2
    assert list(out["month"]) == [1, 2]
    assert list(out["tier"]) == ["Std", "High"]


def test_semantic_relationship_prevents_double_counting():
    fact = pd.DataFrame([{"order_id": 1, "cust_id": "C1", "amount": 50}, {"order_id": 2, "cust_id": "C1", "amount": 75}])
    dim_dup = pd.DataFrame([{"cust_id": "C1", "seg": "VIP"}, {"cust_id": "C1", "seg": "VIP"}])
    res_bad = validate_relationship(fact, "cust_id", dim_dup, "cust_id", "many_to_one")
    assert res_bad["valid"] is False

    joined = build_validated_join(fact, dim_dup, "cust_id", "cust_id", "many_to_one")
    assert joined["amount"].sum() == 125


def test_iq_expressions_lark_safety_and_math():
    df = pd.DataFrame([{"Sales": 200, "Profit": 50}, {"Sales": 300, "Profit": 75}])
    assert validate_expression("DIVIDE(SUM([Profit]), SUM([Sales]), 0)", ["Sales", "Profit"])["valid"] is True
    assert validate_expression("__import__('os').system('ls')")["valid"] is False
    margin = evaluate_expression("DIVIDE(SUM([Profit]), SUM([Sales]), 0)", df)
    assert round(float(margin), 2) == 0.25


def test_duckdb_sql_studio_isolation():
    df = pd.DataFrame([{"region": "East", "sales": 100}, {"region": "West", "sales": 200}])
    res = execute_isolated_sql("SELECT region, SUM(sales) AS total FROM sales_tbl GROUP BY region", {"sales_tbl": df})
    assert res["row_count"] == 2
    with pytest.raises(ValueError):
        execute_isolated_sql("DROP TABLE sales_tbl", {"sales_tbl": df})
    with pytest.raises(ValueError):
        execute_isolated_sql("SELECT * FROM users", {"sales_tbl": df})


def test_ssrf_blocks_internal_hosts():
    with pytest.raises(ValueError):
        validate_safe_external_url("http://127.0.0.1:5000/api/v1/health/live")
    with pytest.raises(ValueError):
        validate_safe_external_url("http://192.168.1.10/data.json")


def test_chart_query_kpi_and_column():
    df = pd.DataFrame([{"cat": "Tech", "val": 120}, {"cat": "Office", "val": 80}])
    kpi = run_chart_query(df, {"chart_type": "kpi", "y_column": "val", "aggregation": "sum"})
    assert kpi["kpi_value"] == 200.0
    col = run_chart_query(df, {"chart_type": "column", "x_column": "cat", "y_column": "val", "aggregation": "sum"})
    assert len(col["traces"]) == 1
