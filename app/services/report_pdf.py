from reportlab.graphics.shapes import Circle, Drawing, Line, Rect
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    Image,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.services.report_charts import (
    render_activity_frequency_chart,
    render_actual_vs_predicted_chart,
    render_anomaly_chart,
    render_bottleneck_chart,
    render_cycle_histogram,
    render_dfg_diagram,
    render_resource_workload_chart,
    render_simulation_chart,
    render_sla_donut,
    render_throughput_chart,
    render_variants_chart,
)

NAVY = colors.HexColor("#172033")
INDIGO = colors.HexColor("#3454D1")
MUTED = colors.HexColor("#64748B")
BORDER = colors.HexColor("#E2E8F0")
BG_ALT = colors.HexColor("#F1F5F9")
GREEN = colors.HexColor("#15803D")
RED = colors.HexColor("#DC2626")
AMBER = colors.HexColor("#B45309")


class NumberedCanvas(canvas.Canvas):
    """Canvas that adds corporate header/footer and 'Page X of Y' numbering after page 1."""

    def __init__(self, *args, **kwargs):
        self._report_meta = kwargs.pop("report_meta", {})
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total_pages = len(self._saved_page_states)
        for idx, state in enumerate(self._saved_page_states, start=1):
            self.__dict__.update(state)
            if idx > 1:
                self._draw_chrome(idx, total_pages)
            super().showPage()
        super().save()

    def _draw_chrome(self, page_num: int, total_pages: int) -> None:
        w, h = A4
        self.saveState()
        # Header
        self.setStrokeColor(BORDER)
        self.setLineWidth(0.6)
        self.line(18 * mm, h - 14 * mm, w - 18 * mm, h - 14 * mm)
        self.setFont("Helvetica-Bold", 8)
        self.setFillColor(INDIGO)
        self.drawString(18 * mm, h - 11.5 * mm, "ProcessIQ")
        self.setFont("Helvetica", 8)
        self.setFillColor(MUTED)
        self.drawRightString(
            w - 18 * mm,
            h - 11.5 * mm,
            self._report_meta.get("title", "Business Process Intelligence Report")[:65],
        )
        # Footer
        self.line(18 * mm, 13 * mm, w - 18 * mm, 13 * mm)
        self.drawString(
            18 * mm,
            9.5 * mm,
            f"Report ID: {self._report_meta.get('report_id', '')[:8]} | Generated: {self._report_meta.get('generated_at', '')}",
        )
        self.drawRightString(w - 18 * mm, 9.5 * mm, f"Page {page_num} of {total_pages}")
        self.restoreState()


def _logo_drawing() -> Drawing:
    d = Drawing(44, 44)
    d.add(Rect(0, 0, 44, 44, rx=8, ry=8, fillColor=INDIGO, strokeColor=INDIGO))
    d.add(Circle(14, 30, 4, fillColor=colors.white, strokeColor=colors.white))
    d.add(Circle(30, 22, 4, fillColor=colors.white, strokeColor=colors.white))
    d.add(Circle(14, 14, 4, fillColor=colors.white, strokeColor=colors.white))
    d.add(Line(14, 30, 30, 22, strokeColor=colors.white, strokeWidth=2))
    d.add(Line(14, 14, 30, 22, strokeColor=colors.white, strokeWidth=2))
    return d


def _styled_table(data: list[list], col_widths: list[float] | None = None) -> Table:
    tbl = Table(data, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 8.5),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 6),
                ("TOPPADDING", (0, 0), (-1, 0), 6),
                ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 1), (-1, -1), 8),
                ("TEXTCOLOR", (0, 1), (-1, -1), NAVY),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, BG_ALT]),
                ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 1), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 1), (-1, -1), 5),
            ]
        )
    )
    return tbl


def build_pdf_report(output_path: str, ctx: dict) -> None:
    """Build a multi-page corporate A4 executive PDF report using ReportLab Platypus."""
    styles = getSampleStyleSheet()
    s_title = ParagraphStyle(
        "PIQTitle", parent=styles["Title"], fontName="Helvetica-Bold", fontSize=22, leading=26, textColor=NAVY, alignment=0
    )
    s_h1 = ParagraphStyle(
        "PIQH1", parent=styles["Heading1"], fontName="Helvetica-Bold", fontSize=13.5, leading=18, textColor=NAVY, spaceBefore=10, spaceAfter=6
    )
    s_h2 = ParagraphStyle(
        "PIQH2", parent=styles["Heading2"], fontName="Helvetica-Bold", fontSize=10.5, leading=14, textColor=INDIGO, spaceBefore=8, spaceAfter=4
    )
    s_body = ParagraphStyle(
        "PIQBody", parent=styles["Normal"], fontName="Helvetica", fontSize=9.2, leading=13.5, textColor=NAVY, spaceAfter=5
    )
    s_muted = ParagraphStyle(
        "PIQMuted", parent=styles["Normal"], fontName="Helvetica", fontSize=8.2, leading=11.5, textColor=MUTED, spaceAfter=4
    )

    sections = set(ctx.get("sections") or [])
    kpis = ctx.get("kpis") or {}
    ds_info = ctx.get("dataset_info") or {}
    graph = ctx.get("graph") or {}
    perf = ctx.get("performance") or {}
    bn = ctx.get("bottlenecks") or {}
    variants = ctx.get("variants") or {}
    anom = ctx.get("anomaly_run")
    rt_run = ctx.get("rt_run")
    sla_run = ctx.get("sla_run")
    sim_run = ctx.get("sim_run")
    recs = ctx.get("recommendations") or []

    story = []

    # 1. Cover Page
    story.append(Spacer(1, 18 * mm))
    story.append(_logo_drawing())
    story.append(Spacer(1, 8 * mm))
    story.append(Paragraph("PROCESSIQ ANALYTICS", ParagraphStyle("Eyebrow", fontName="Helvetica-Bold", fontSize=9, textColor=INDIGO)))
    story.append(Spacer(1, 3 * mm))
    story.append(Paragraph(ctx.get("title", "Business Process Intelligence Report"), s_title))
    story.append(Spacer(1, 4 * mm))
    story.append(Paragraph(f"Report Type: {ctx.get('report_type_label', 'Executive Summary')}", s_muted))
    story.append(Spacer(1, 14 * mm))

    cover_rows = [
        ["Metadata Field", "Value"],
        ["Workspace", ctx.get("workspace_name", "—")],
        ["Project", ctx.get("project_name", "—")],
        ["Organization", ctx.get("organization") or "Not specified"],
        ["Selected Dataset", ds_info.get("name", "—")],
        ["Reporting Period", ctx.get("reporting_period", "Full dataset range")],
        ["Generated At", ctx.get("generated_at", "")],
        ["Report ID", ctx.get("report_id", "")],
        ["Prepared By", "ProcessIQ Analytics Engine"],
    ]
    story.append(_styled_table(cover_rows, col_widths=[55 * mm, 115 * mm]))
    story.append(PageBreak())

    sec_num = 1

    # Table of Contents
    if len(sections) >= 4:
        story.append(Paragraph("Contents", s_h1))
        toc_labels = [
            ("executive_summary", "Executive Summary"),
            ("dataset_overview", "Dataset Overview & Quality"),
            ("kpi_dashboard", "KPI Dashboard"),
            ("process_discovery", "Process Discovery (DFG)"),
            ("performance_analytics", "Performance Analytics"),
            ("bottleneck_analysis", "Bottleneck Analysis"),
            ("resource_performance", "Resource Performance"),
            ("anomaly_detection", "Anomaly Detection"),
            ("predictive_analytics", "Predictive Analytics"),
            ("simulation", "What-If Simulation"),
            ("recommendations", "Recommendations & Action Plan"),
            ("methodology", "Conclusion & Methodology"),
        ]
        idx = 1
        for key, lbl in toc_labels:
            if key in sections:
                story.append(Paragraph(f"{idx}. {lbl}", s_body))
                idx += 1
        story.append(Spacer(1, 6 * mm))

    # Executive Summary
    if "executive_summary" in sections:
        story.append(Paragraph(f"{sec_num}. Executive Summary", s_h1))
        sec_num += 1
        story.append(Paragraph(f"Source: {ctx.get('summary_source', 'Deterministic Analytics Engine')}", s_muted))
        med_h = (kpis.get("median_cycle_time_seconds") or kpis.get("median_observed_span_seconds") or 0) / 3600.0
        avg_h = ctx.get("avg_cycle_hours", 0.0)
        sla_rate = kpis.get("sla_breach_rate")
        sla_comp = f"{(1 - sla_rate) * 100:.1f}%" if sla_rate is not None else "Not configured"
        rew_rate = kpis.get("rework_rate")
        rew_str = f"{rew_rate * 100:.1f}%" if rew_rate is not None else "0.0%"
        top_bn = bn.get("items", [{}])[0].get("transition", "None identified") if bn.get("items") else "None identified"
        story.append(
            Paragraph(
                f"This report evaluates <b>{kpis.get('total_cases', 0):,}</b> process cases comprising "
                f"<b>{ds_info.get('event_count', 0):,}</b> timestamped events ({kpis.get('completed_cases', 0):,} completed). "
                f"Observed mean duration is <b>{avg_h:.1f} hours</b> (median <b>{med_h:.1f} hours</b>). "
                f"SLA compliance is <b>{sla_comp}</b> and case rework rate is <b>{rew_str}</b>. "
                f"The primary transition bottleneck is <b>{top_bn}</b>.",
                s_body,
            )
        )

    # Dataset Overview
    if "dataset_overview" in sections:
        story.append(Paragraph(f"{sec_num}. Dataset Overview & Quality Summary", s_h1))
        sec_num += 1
        ds_rows = [
            ["Attribute", "Value", "Attribute", "Value"],
            ["Dataset Name", ds_info.get("name", "—"), "Total Events", f"{ds_info.get('event_count', 0):,}"],
            ["Unique Cases", f"{ds_info.get('case_count', 0):,}", "Unique Activities", str(ds_info.get("unique_activities", 0))],
            ["Unique Resources", str(ds_info.get("unique_resources", 0)), "Date Range", ds_info.get("date_range", "—")],
            ["Validation Errors", str(ds_info.get("error_count", 0)), "Warnings / Duplicates", str(ds_info.get("warning_count", 0))],
            ["SLA Rule", ds_info.get("sla_rule", "Not configured"), "Completion Rule", ds_info.get("completion_rule", "Case status / observed")],
        ]
        story.append(_styled_table(ds_rows, col_widths=[38 * mm, 47 * mm, 38 * mm, 47 * mm]))
        story.append(Spacer(1, 4 * mm))

    # KPI Dashboard (styled KPI Cards grid)
    if "kpi_dashboard" in sections:
        story.append(Paragraph(f"{sec_num}. Key Performance Indicators", s_h1))
        sec_num += 1
        med_h = (kpis.get("median_cycle_time_seconds") or kpis.get("median_observed_span_seconds") or 0) / 3600.0
        p90_h = (kpis.get("p90_cycle_time_seconds") or kpis.get("p90_observed_span_seconds") or 0) / 3600.0
        avg_h = ctx.get("avg_cycle_hours", 0.0)
        sla_breach = f"{kpis['sla_breach_rate'] * 100:.1f}%" if kpis.get("sla_breach_rate") is not None else "N/A"
        sla_ok = f"{(1 - kpis['sla_breach_rate']) * 100:.1f}%" if kpis.get("sla_breach_rate") is not None else "N/A"
        rew = f"{kpis['rework_rate'] * 100:.1f}%" if kpis.get("rework_rate") is not None else "N/A"

        def _card(label: str, val: str, sub: str = "", accent=NAVY):
            return Paragraph(
                f"<font size=7.5 color='#64748B'>{label}</font><br/>"
                f"<font size=13 color='{accent.hexval()}'><b>{val}</b></font><br/>"
                f"<font size=7 color='#64748B'>{sub}</font>",
                s_body,
            )

        sla_color = GREEN if (kpis.get("sla_breach_rate") is not None and kpis["sla_breach_rate"] < 0.15) else RED
        rew_color = AMBER if (kpis.get("rework_rate") is not None and kpis["rework_rate"] >= 0.10) else NAVY

        card_grid = Table(
            [
                [
                    _card("TOTAL CASES", f"{kpis.get('total_cases', 0):,}", f"Completed: {kpis.get('completed_cases', 0):,}"),
                    _card("MEDIAN CYCLE TIME", f"{med_h:.1f} h", f"Average: {avg_h:.1f} h | P90: {p90_h:.1f} h", INDIGO),
                    _card("SLA COMPLIANCE", sla_ok, f"Breach rate: {sla_breach}", sla_color),
                    _card("REWORK RATE", rew, f"Variants: {len(variants.get('items', []))}", rew_color),
                ],
                [
                    _card("THROUGHPUT", f"{kpis.get('throughput_per_day', 0)}", "cases / day"),
                    _card("UNIQUE ACTIVITIES", str(ds_info.get("unique_activities", 0)), f"Resources: {ds_info.get('unique_resources', 0)}"),
                    _card("TOTAL EVENTS", f"{ds_info.get('event_count', 0):,}", "Committed log records"),
                    _card("SLA THRESHOLD", ds_info.get("sla_rule", "Not configured"), "Configured target"),
                ],
            ],
            colWidths=[42.5 * mm] * 4,
        )
        card_grid.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), BG_ALT),
                    ("BOX", (0, 0), (-1, -1), 0.6, BORDER),
                    ("INNERGRID", (0, 0), (-1, -1), 0.6, BORDER),
                    ("TOPPADDING", (0, 0), (-1, -1), 7),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                    ("LEFTPADDING", (0, 0), (-1, -1), 7),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]
            )
        )
        story.append(card_grid)
        story.append(Spacer(1, 6 * mm))

    # Process Discovery
    if "process_discovery" in sections:
        dfg_buf = render_dfg_diagram(graph, bn)
        if dfg_buf:
            story.append(
                KeepTogether(
                    [
                        Paragraph(f"{sec_num}. Process Discovery (Directly-Follows Graph)", s_h1),
                        Image(dfg_buf, width=170 * mm, height=95 * mm),
                        Paragraph("Note: DFG reflects observed adjacent transitions and is not a formal executable Petri net.", s_muted),
                    ]
                )
            )
            sec_num += 1

    # Performance Analytics
    if "performance_analytics" in sections:
        story.append(Paragraph(f"{sec_num}. Performance Analytics", s_h1))
        sec_num += 1
        for fn, title_note, w_mm, h_mm in [
            (lambda: render_activity_frequency_chart(perf), "Activity frequency shows event volume across process steps.", 165, 76),
            (lambda: render_throughput_chart(kpis), "Daily started vs. completed case volume across the reporting window.", 165, 72),
            (lambda: render_cycle_histogram(kpis), "Distribution of observed/completed case durations in hours.", 165, 72),
            (lambda: render_sla_donut(kpis), "Proportion of completed cases meeting vs. breaching configured SLA thresholds.", 115, 78),
            (lambda: render_variants_chart(variants), "Top 10 process variants and cumulative case coverage.", 165, 72),
        ]:
            buf = fn()
            if buf:
                story.append(KeepTogether([Image(buf, width=w_mm * mm, height=h_mm * mm), Paragraph(title_note, s_muted)]))

    # Bottleneck Analysis
    if "bottleneck_analysis" in sections:
        story.append(Paragraph(f"{sec_num}. Bottleneck Analysis", s_h1))
        sec_num += 1
        story.append(Paragraph(bn.get("caveat", "Inter-event gaps represent elapsed time between consecutive timestamps."), s_muted))
        bn_buf = render_bottleneck_chart(bn)
        if bn_buf:
            story.append(Image(bn_buf, width=165 * mm, height=82 * mm))
        items = bn.get("items", [])[:12]
        if items:
            total_gap = sum(b["median_gap_seconds"] * b["occurrences"] for b in bn.get("items", [])) or 1.0
            bn_rows = [["Transition", "Freq", "Median (h)", "P90 (h)", "Share", "Recommended Action"]]
            for b in items:
                share = (b["median_gap_seconds"] * b["occurrences"]) / total_gap * 100.0
                bn_rows.append(
                    [
                        Paragraph(b["transition"], s_muted),
                        str(b["occurrences"]),
                        f"{b['median_gap_seconds'] / 3600:.1f}",
                        f"{b['p90_gap_seconds'] / 3600:.1f}",
                        f"{share:.1f}%",
                        Paragraph("Review handoff & queue capacity", s_muted),
                    ]
                )
            story.append(_styled_table(bn_rows, col_widths=[50 * mm, 16 * mm, 20 * mm, 18 * mm, 16 * mm, 50 * mm]))
            story.append(Spacer(1, 4 * mm))

    # Resource Performance
    if "resource_performance" in sections:
        story.append(Paragraph(f"{sec_num}. Resource Performance & Workload", s_h1))
        sec_num += 1
        story.append(Paragraph(perf.get("workload_note", "Workload reflects assigned event counts, not capacity utilization."), s_muted))
        res_buf = render_resource_workload_chart(perf)
        if res_buf:
            story.append(Image(res_buf, width=165 * mm, height=76 * mm))
        res_items = perf.get("resources", [])[:15]
        if res_items:
            res_rows = [["Resource", "Assigned Events", "Distinct Cases"]] + [
                [r["resource"], str(r["event_count"]), str(r["case_count"])] for r in res_items
            ]
            story.append(_styled_table(res_rows, col_widths=[90 * mm, 40 * mm, 40 * mm]))
            story.append(Spacer(1, 4 * mm))

    # Anomaly Detection
    if "anomaly_detection" in sections:
        story.append(Paragraph(f"{sec_num}. Anomaly Detection", s_h1))
        sec_num += 1
        if anom and anom.status == "completed":
            m = anom.metrics_json or {}
            story.append(
                Paragraph(
                    f"Model: <b>{anom.algorithm}</b> | Cases Evaluated: <b>{m.get('completed_cases_evaluated', 0)}</b> | "
                    f"IsolationForest Flagged: <b>{m.get('flagged_count', 0)}</b> | IQR Flagged: <b>{m.get('iqr_flagged_count', 0)}</b>.",
                    s_body,
                )
            )
            abuf = render_anomaly_chart(anom.payload_json)
            if abuf:
                story.append(Image(abuf, width=160 * mm, height=68 * mm))
            top_a = (anom.payload_json or {}).get("anomalies", [])[:8]
            if top_a:
                arows = [["Case ID", "Score", "Duration (h)", "Events", "Evidence"]]
                for a in top_a:
                    arows.append(
                        [
                            a["external_case_id"],
                            str(a["anomaly_score"]),
                            f"{a['duration_seconds'] / 3600:.1f}",
                            str(a["event_count"]),
                            Paragraph("; ".join(a.get("evidence", [])), s_muted),
                        ]
                    )
                story.append(_styled_table(arows, col_widths=[28 * mm, 18 * mm, 24 * mm, 18 * mm, 82 * mm]))
            story.append(Paragraph("Limitation: Anomaly scores are exploratory indicators, not proof of fraud.", s_muted))
        else:
            story.append(Paragraph("Anomaly detection has not been executed for this dataset version (unavailable).", s_muted))

    # Predictive Analytics
    if "predictive_analytics" in sections:
        story.append(Paragraph(f"{sec_num}. Predictive Analytics", s_h1))
        sec_num += 1
        if rt_run and rt_run.status == "completed":
            m = rt_run.metrics_json or {}
            story.append(Paragraph("Remaining Completion Time (Regression)", s_h2))
            story.append(
                Paragraph(
                    f"Best Model: <b>{rt_run.algorithm}</b> | MAE: <b>{m.get('mae_seconds', 0) / 3600:.2f}h</b> "
                    f"(Baseline: {m.get('baseline_mae_seconds', 0) / 3600:.2f}h) | RMSE: <b>{m.get('rmse_seconds', 0) / 3600:.2f}h</b> | R²: <b>{m.get('r2')}</b>.",
                    s_body,
                )
            )
            avp_buf = render_actual_vs_predicted_chart((rt_run.payload_json or {}).get("actual_vs_predicted", []))
            if avp_buf:
                story.append(Image(avp_buf, width=135 * mm, height=78 * mm))
        else:
            story.append(Paragraph("Remaining-time regression model has not been trained for this dataset version.", s_muted))

        if sla_run and sla_run.status == "completed":
            sm = sla_run.metrics_json or {}
            cm = sm.get("confusion_matrix", [[0, 0], [0, 0]])
            story.append(Paragraph("SLA Breach Risk (Classification)", s_h2))
            story.append(
                Paragraph(
                    f"Best Model: <b>{sla_run.algorithm}</b> | Precision: <b>{sm.get('precision')}</b> | "
                    f"Recall: <b>{sm.get('recall')}</b> | F1: <b>{sm.get('f1')}</b> | ROC-AUC: <b>{sm.get('roc_auc')}</b>.",
                    s_body,
                )
            )
            cm_rows = [
                ["Confusion Matrix (Test Set)", "Predicted Within SLA (0)", "Predicted Breach (1)"],
                ["Actual Within SLA (0)", str(cm[0][0]), str(cm[0][1])],
                ["Actual Breach (1)", str(cm[1][0]), str(cm[1][1])],
            ]
            story.append(_styled_table(cm_rows, col_widths=[60 * mm, 55 * mm, 55 * mm]))

    # Simulation
    if "simulation" in sections:
        story.append(Paragraph(f"{sec_num}. What-If Simulation", s_h1))
        sec_num += 1
        if sim_run and sim_run.status == "completed":
            sr = sim_run.result_json or {}
            base = sr.get("baseline", {})
            scen = sr.get("scenario", {})
            story.append(Paragraph(f"Scenario: <b>{sim_run.scenario.name}</b> ({sim_run.replications} replications, seed={sim_run.seed})", s_body))
            srows = [
                ["Metric (Simulated)", "Baseline", "Scenario"],
                ["Mean Completed (Horizon)", str(base.get("completed_mean")), str(scen.get("completed_mean"))],
                ["Mean Cycle Time (hours)", f"{base.get('cycle_hours_mean')}h", f"{scen.get('cycle_hours_mean')}h"],
                ["Mean Wait Time (hours)", f"{base.get('wait_hours_mean')}h", f"{scen.get('wait_hours_mean')}h"],
            ]
            story.append(_styled_table(srows, col_widths=[70 * mm, 50 * mm, 50 * mm]))
            sbuf = render_simulation_chart(sr)
            if sbuf:
                story.append(Image(sbuf, width=140 * mm, height=72 * mm))
            story.append(Paragraph(sr.get("assumptions", {}).get("note", "Simulated results rely on assumed capacities and service times."), s_muted))
        else:
            story.append(Paragraph("No simulation run recorded for this analysis.", s_muted))

    # Recommendations & Action Plan
    if "recommendations" in sections:
        story.append(Paragraph(f"{sec_num}. Recommendations & Operational Action Plan", s_h1))
        sec_num += 1
        if recs:
            plan_rows = [["ID", "Priority", "Recommendation", "Suggested Dept / Timeframe", "Supporting Evidence"]]
            for r in recs:
                dept = "Operations" if r["category"] in {"bottleneck", "rework"} else "Process Excellence"
                tf = "Immediate (1-2 wks)" if r["priority"] == "high" else "Short-term (1 mo)"
                plan_rows.append(
                    [
                        r["evidence_id"],
                        r["priority"].upper(),
                        Paragraph(f"<b>{r['title']}</b><br/>{r['suggested_action']}", s_muted),
                        Paragraph(f"Recommended: {dept}<br/>{tf}", s_muted),
                        Paragraph(r["metric_value"], s_muted),
                    ]
                )
            story.append(_styled_table(plan_rows, col_widths=[20 * mm, 18 * mm, 58 * mm, 36 * mm, 38 * mm]))
        else:
            story.append(Paragraph("No high-priority rule recommendations triggered.", s_muted))

    # Conclusion & Methodology
    if "methodology" in sections:
        story.append(Paragraph(f"{sec_num}. Conclusion & Methodology", s_h1))
        story.append(
            Paragraph(
                "ProcessIQ computes metrics deterministically from committed event logs sorted by UTC timestamp and source row order. "
                "Timestamp-only logs measure inter-event elapsed time rather than separate queue vs. service duration. "
                "Predictive models use strict chronological case-level splits with prefix-only features to prevent target leakage.",
                s_body,
            )
        )

    doc = SimpleDocTemplate(
        output_path,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=20 * mm,
        bottomMargin=18 * mm,
        title=ctx.get("title", "ProcessIQ Report"),
    )
    doc.build(
        story,
        canvasmaker=lambda *args, **kwargs: NumberedCanvas(
            *args,
            report_meta={
                "title": ctx.get("title", "ProcessIQ Report"),
                "report_id": ctx.get("report_id", ""),
                "generated_at": ctx.get("generated_at", ""),
            },
            **kwargs,
        ),
    )
