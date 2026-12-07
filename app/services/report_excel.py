from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_cell(value):
    if isinstance(value, str) and value.startswith(FORMULA_PREFIXES):
        return "'" + value
    return value


def _style_sheet(ws, headers: list[str], rows: list[list], number_formats: dict[int, str] | None = None):
    header_fill = PatternFill(start_color="3454D1", end_color="3454D1", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF", size=10)
    ws.append([sanitize_cell(h) for h in headers])
    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font

    for r in rows:
        ws.append([sanitize_cell(v) for v in r])

    ws.freeze_panes = "A2"
    if rows:
        ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{len(rows) + 1}"

    if number_formats:
        for row_idx in range(2, len(rows) + 2):
            for col_idx, fmt in number_formats.items():
                ws.cell(row=row_idx, column=col_idx).number_format = fmt

    for col_idx in range(1, len(headers) + 1):
        max_len = max(
            (len(str(ws.cell(row=r, column=col_idx).value or "")) for r in range(1, min(len(rows) + 2, 100))),
            default=12,
        )
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max(max_len + 4, 14), 45)


def build_excel_report(output_path: str, ctx: dict) -> None:
    """Build a multi-sheet formatted OpenPyXL Excel workbook with native charts."""
    wb = Workbook()
    wb.remove(wb.active)

    kpis = ctx.get("kpis") or {}
    ds_info = ctx.get("dataset_info") or {}
    perf = ctx.get("performance") or {}
    bn = ctx.get("bottlenecks") or {}
    variants = ctx.get("variants") or {}
    recs = ctx.get("recommendations") or []
    anom = ctx.get("anomaly_run")
    rt_run = ctx.get("rt_run")
    sla_run = ctx.get("sla_run")
    sim_run = ctx.get("sim_run")

    # 1. Executive Summary
    ws_sum = wb.create_sheet("Executive Summary")
    _style_sheet(
        ws_sum,
        ["Field", "Value"],
        [
            ["Report Title", ctx.get("title", "")],
            ["Report Type", ctx.get("report_type_label", "")],
            ["Workspace", ctx.get("workspace_name", "")],
            ["Project", ctx.get("project_name", "")],
            ["Dataset", ds_info.get("name", "")],
            ["Total Events", ds_info.get("event_count", 0)],
            ["Total Cases", kpis.get("total_cases", 0)],
            ["Completed Cases", kpis.get("completed_cases", 0)],
            ["Generated At", ctx.get("generated_at", "")],
            ["Report ID", ctx.get("report_id", "")],
        ],
    )

    # 2. KPI Dashboard
    ws_kpi = wb.create_sheet("KPI Dashboard")
    med_h = (kpis.get("median_cycle_time_seconds") or kpis.get("median_observed_span_seconds") or 0) / 3600.0
    p90_h = (kpis.get("p90_cycle_time_seconds") or kpis.get("p90_observed_span_seconds") or 0) / 3600.0
    _style_sheet(
        ws_kpi,
        ["Metric", "Value", "Unit"],
        [
            ["Total Cases", kpis.get("total_cases", 0), "cases"],
            ["Completed Cases", kpis.get("completed_cases", 0), "cases"],
            ["Average Cycle Time", round(ctx.get("avg_cycle_hours", 0.0), 2), "hours"],
            ["Median Cycle Time", round(med_h, 2), "hours"],
            ["P90 Cycle Time", round(p90_h, 2), "hours"],
            ["SLA Breach Rate", kpis.get("sla_breach_rate") if kpis.get("sla_breach_rate") is not None else "N/A", "ratio"],
            ["Rework Rate", kpis.get("rework_rate") if kpis.get("rework_rate") is not None else "N/A", "ratio"],
            ["Throughput", kpis.get("throughput_per_day", 0), "cases/day"],
        ],
    )

    # 3. Activity Analysis + Native Chart
    acts = perf.get("activities", [])
    if acts:
        ws_act = wb.create_sheet("Activity Analysis")
        _style_sheet(
            ws_act,
            ["Activity", "Event Count", "Case Count", "Median Incoming Gap (h)", "P90 Incoming Gap (h)"],
            [
                [
                    a["activity"],
                    a["event_count"],
                    a["case_count"],
                    round(a["median_incoming_gap_seconds"] / 3600.0, 2) if a.get("median_incoming_gap_seconds") is not None else None,
                    round(a["p90_incoming_gap_seconds"] / 3600.0, 2) if a.get("p90_incoming_gap_seconds") is not None else None,
                ]
                for a in acts
            ],
            number_formats={4: "0.00", 5: "0.00"},
        )
        chart = BarChart()
        chart.title = "Activity Event Frequency"
        data_ref = Reference(ws_act, min_col=2, min_row=1, max_row=len(acts) + 1)
        cats_ref = Reference(ws_act, min_col=1, min_row=2, max_row=len(acts) + 1)
        chart.add_data(data_ref, titles_from_data=True)
        chart.set_categories(cats_ref)
        ws_act.add_chart(chart, "G2")

    # 4. Bottlenecks
    bn_items = bn.get("items", [])
    if bn_items:
        ws_bn = wb.create_sheet("Bottlenecks")
        _style_sheet(
            ws_bn,
            ["Transition", "Occurrences", "Affected Cases", "Median Gap (h)", "P90 Gap (h)", "Total Excess (h)"],
            [
                [
                    b["transition"],
                    b["occurrences"],
                    b["affected_cases"],
                    round(b["median_gap_seconds"] / 3600.0, 2),
                    round(b["p90_gap_seconds"] / 3600.0, 2),
                    round(b["estimated_excess_seconds_total"] / 3600.0, 2),
                ]
                for b in bn_items
            ],
            number_formats={4: "0.00", 5: "0.00", 6: "0.00"},
        )

    # 5. Resource Workload
    res_items = perf.get("resources", [])
    if res_items:
        ws_res = wb.create_sheet("Resource Workload")
        _style_sheet(
            ws_res,
            ["Resource", "Assigned Events", "Distinct Cases"],
            [[r["resource"], r["event_count"], r["case_count"]] for r in res_items],
        )

    # 6. Process Variants
    var_items = variants.get("items", [])
    if var_items:
        ws_var = wb.create_sheet("Process Variants")
        _style_sheet(
            ws_var,
            ["Rank", "Sequence", "Case Count", "Share", "Cumulative Coverage", "Median Duration (h)", "Rework Cases"],
            [
                [
                    v["rank"],
                    " -> ".join(v["sequence"]),
                    v["case_count"],
                    v["share"],
                    v["cumulative_coverage"],
                    round(v["median_duration_seconds"] / 3600.0, 2),
                    v["rework_cases"],
                ]
                for v in var_items[:200]
            ],
            number_formats={4: "0.0%", 5: "0.0%", 6: "0.00"},
        )

    # 7. Case Analysis (up to 1,000 cases)
    case_rows = ctx.get("case_rows") or []
    if case_rows:
        ws_cases = wb.create_sheet("Case Analysis")
        _style_sheet(
            ws_cases,
            ["Case ID", "Completed", "Events", "Duration (h)"],
            case_rows[:2000],
            number_formats={4: "0.00"},
        )

    # 8. Anomalies
    if anom and anom.status == "completed":
        ws_anom = wb.create_sheet("Anomalies")
        _style_sheet(
            ws_anom,
            ["Case ID", "Anomaly Score", "IsoForest Flag", "Duration (h)", "Events", "Evidence"],
            [
                [
                    a["external_case_id"],
                    a["anomaly_score"],
                    str(a["is_flagged"]),
                    round(a["duration_seconds"] / 3600.0, 2),
                    a["event_count"],
                    "; ".join(a.get("evidence", [])),
                ]
                for a in (anom.payload_json or {}).get("anomalies", [])
            ],
            number_formats={2: "0.0000", 4: "0.00"},
        )

    # 9. Predictions
    if (rt_run and rt_run.status == "completed") or (sla_run and sla_run.status == "completed"):
        ws_pred = wb.create_sheet("Predictions")
        pred_rows = []
        if rt_run and rt_run.status == "completed":
            m = rt_run.metrics_json or {}
            pred_rows.append(["Remaining Time", rt_run.algorithm, "MAE (h)", round(m.get("mae_seconds", 0) / 3600.0, 2)])
            pred_rows.append(["Remaining Time", rt_run.algorithm, "R2", m.get("r2")])
        if sla_run and sla_run.status == "completed":
            sm = sla_run.metrics_json or {}
            pred_rows.append(["SLA Risk", sla_run.algorithm, "Precision / Recall / F1", f"{sm.get('precision')} / {sm.get('recall')} / {sm.get('f1')}"])
            pred_rows.append(["SLA Risk", sla_run.algorithm, "ROC-AUC", sm.get("roc_auc")])
        _style_sheet(ws_pred, ["Task", "Algorithm", "Metric", "Value"], pred_rows)

    # 10. Simulation
    if sim_run and sim_run.status == "completed":
        sr = sim_run.result_json or {}
        base = sr.get("baseline", {})
        scen = sr.get("scenario", {})
        ws_sim = wb.create_sheet("Simulation")
        _style_sheet(
            ws_sim,
            ["Metric", "Baseline", "Scenario"],
            [
                ["Completed (Mean)", base.get("completed_mean"), scen.get("completed_mean")],
                ["Cycle Time (h)", base.get("cycle_hours_mean"), scen.get("cycle_hours_mean")],
                ["Wait Time (h)", base.get("wait_hours_mean"), scen.get("wait_hours_mean")],
            ],
        )

    # 11. Recommendations
    if recs:
        ws_rec = wb.create_sheet("Recommendations")
        _style_sheet(
            ws_rec,
            ["Evidence ID", "Priority", "Title", "Metric Value", "Suggested Action", "Limitation"],
            [
                [r["evidence_id"], r["priority"], r["title"], r["metric_value"], r["suggested_action"], r["limitation"]]
                for r in recs
            ],
        )

    wb.save(output_path)
