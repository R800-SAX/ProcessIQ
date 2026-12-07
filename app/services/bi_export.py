import io
import os
import uuid
from datetime import UTC, datetime

import matplotlib
import pandas as pd
from flask import current_app
from openpyxl import Workbook
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from app.models.bi import BIDashboard, BIDataset
from app.services.report_excel import _style_sheet, sanitize_cell
from app.services.report_pdf import INDIGO, NAVY, NumberedCanvas, _logo_drawing
from engines.bi.chart_query import apply_bi_filters, run_chart_query
from engines.bi.connectors import load_bi_dataframe


def _bi_exports_dir() -> str:
    d = os.path.join(current_app.instance_path, "bi_exports")
    os.makedirs(d, exist_ok=True)
    return d


def _render_widget_chart_png(title: str, query_res: dict) -> io.BytesIO | None:
    rows = query_res.get("rows") or []
    if not rows:
        return None
    keys = list(rows[0].keys())
    if len(keys) < 2:
        return None
    x_key, y_key = keys[0], keys[1]
    sub = rows[:12]
    fig, ax = plt.subplots(figsize=(6.6, 2.9))
    ax.bar([str(r[x_key])[:18] for r in sub], [float(r[y_key] or 0) for r in sub], color="#3454D1")
    ax.set_title(title, fontsize=10, fontweight="bold", color="#172033", loc="left")
    ax.tick_params(axis="x", rotation=25, labelsize=7.5)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=200, bbox_inches="tight", facecolor="#FFFFFF")
    plt.close(fig)
    buf.seek(0)
    return buf


def export_bi_dashboard(
    dashboard: BIDashboard,
    fmt: str,
    datasets_map: dict[str, BIDataset],
    filters: list[dict] | None = None,
) -> tuple[str, str]:
    """Export a BI Dashboard to corporate PDF, multi-sheet Excel, or formula-safe CSV."""
    fmt = fmt.lower().strip()
    if fmt not in {"pdf", "xlsx", "csv"}:
        raise ValueError("Supported export formats: pdf, xlsx, csv.")

    key = f"{uuid.uuid4().hex}.{fmt}"
    out_path = os.path.join(_bi_exports_dir(), key)
    generated_at = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")

    # Cache loaded DataFrames per dataset ID
    df_cache: dict[str, pd.DataFrame] = {}
    for ds_id, ds in datasets_map.items():
        if ds.storage_key:
            df_cache[ds_id] = load_bi_dataframe(ds.storage_key)

    active_filters = filters if filters is not None else (dashboard.filters_json or [])

    if fmt == "csv":
        if df_cache:
            first_df = next(iter(df_cache.values()))
            filtered = apply_bi_filters(first_df, active_filters).head(10000)
            for col in filtered.select_dtypes(include=["object"]).columns:
                filtered[col] = filtered[col].map(sanitize_cell)
            filtered.to_csv(out_path, index=False)
        else:
            pd.DataFrame([{"dashboard": dashboard.title}]).to_csv(out_path, index=False)
        return out_path, f"{dashboard.title.replace(' ', '_')}.{fmt}"

    if fmt == "xlsx":
        wb = Workbook()
        wb.remove(wb.active)
        ws_sum = wb.create_sheet("Dashboard Summary")
        _style_sheet(
            ws_sum,
            ["Field", "Value"],
            [
                ["Dashboard Title", dashboard.title],
                ["Published", str(dashboard.is_published)],
                ["Version", dashboard.version],
                ["Active Filters", str(active_filters)],
                ["Generated At", generated_at],
            ],
        )
        for page in dashboard.pages:
            for idx, w in enumerate(page.widgets, start=1):
                cfg = w.config_json or {}
                ds_id = cfg.get("bi_dataset_id")
                if ds_id and ds_id in df_cache:
                    qres = run_chart_query(df_cache[ds_id], cfg, filters=active_filters)
                    rows = qres.get("rows") or []
                    if rows:
                        sname = f"{page.title[:12]}_{idx}"[:31]
                        ws = wb.create_sheet(sname)
                        headers = list(rows[0].keys())
                        _style_sheet(ws, headers, [[r.get(h) for h in headers] for r in rows])
        wb.save(out_path)
        return out_path, f"{dashboard.title.replace(' ', '_')}.{fmt}"

    # PDF via ReportLab Platypus
    styles = getSampleStyleSheet()
    s_title = ParagraphStyle("BITitle", parent=styles["Title"], fontName="Helvetica-Bold", fontSize=20, textColor=NAVY, alignment=0)
    s_h1 = ParagraphStyle("BIH1", parent=styles["Heading1"], fontName="Helvetica-Bold", fontSize=13, textColor=NAVY, spaceBefore=8, spaceAfter=6)
    s_body = ParagraphStyle("BIBody", parent=styles["Normal"], fontName="Helvetica", fontSize=9.2, textColor=NAVY, spaceAfter=5)

    story = [
        Spacer(1, 16 * mm),
        _logo_drawing(),
        Spacer(1, 6 * mm),
        Paragraph("PROCESSIQ BI STUDIO", ParagraphStyle("Eyebrow", fontName="Helvetica-Bold", fontSize=9, textColor=INDIGO)),
        Spacer(1, 2 * mm),
        Paragraph(dashboard.title, s_title),
        Spacer(1, 4 * mm),
        Paragraph(f"Generated: {generated_at} | Version: v{dashboard.version} | Active Filters: {len(active_filters)}", s_body),
        PageBreak(),
    ]

    for page in dashboard.pages:
        story.append(Paragraph(f"Page: {page.title}", s_h1))
        for w in page.widgets:
            cfg = w.config_json or {}
            ds_id = cfg.get("bi_dataset_id")
            if w.widget_type == "text":
                story.append(Paragraph(f"<b>{w.title}</b>: {cfg.get('text', '')}", s_body))
                continue
            if ds_id and ds_id in df_cache:
                qres = run_chart_query(df_cache[ds_id], cfg, filters=active_filters)
                if w.widget_type == "kpi" or cfg.get("chart_type") == "kpi":
                    story.append(Paragraph(f"<b>{w.title}</b>: {qres.get('kpi_value', 0):,}", s_body))
                else:
                    buf = _render_widget_chart_png(w.title, qres)
                    if buf:
                        story.append(Image(buf, width=165 * mm, height=72 * mm))
                    elif qres.get("rows"):
                        rows = qres["rows"][:15]
                        headers = list(rows[0].keys())[:6]
                        tbl_data = [headers] + [[str(r.get(h, ""))[:30] for h in headers] for r in rows]
                        t = Table(tbl_data, repeatRows=1)
                        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), NAVY), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONTSIZE", (0, 0), (-1, -1), 8)]))
                        story.append(t)
        story.append(Spacer(1, 4 * mm))

    doc = SimpleDocTemplate(out_path, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=20 * mm, bottomMargin=18 * mm)
    doc.build(
        story,
        canvasmaker=lambda *a, **kw: NumberedCanvas(
            *a, report_meta={"title": dashboard.title, "report_id": dashboard.id, "generated_at": generated_at}, **kw
        ),
    )
    return out_path, f"{dashboard.title.replace(' ', '_')}.pdf"
