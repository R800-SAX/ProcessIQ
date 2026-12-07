import pandas as pd

from engines.bi.iq_expressions import evaluate_expression


def apply_bi_filters(df: pd.DataFrame, filters: list[dict] | None = None) -> pd.DataFrame:
    """Apply visual, page, report, or cross-filter slicers to a DataFrame."""
    if not filters:
        return df
    out = df.copy()
    for f in filters:
        col = f.get("column")
        ftype = f.get("type", "in")
        val = f.get("value")
        if not col or col not in out.columns or val is None or val == "" or val == []:
            continue
        if ftype == "eq":
            out = out[out[col].astype(str) == str(val)]
        elif ftype == "in" and isinstance(val, list):
            allowed = {str(v) for v in val}
            out = out[out[col].astype(str).isin(allowed)]
        elif ftype == "search":
            out = out[out[col].astype(str).str.contains(str(val), case=False, na=False)]
        elif ftype == "numeric_range" and isinstance(val, dict):
            num = pd.to_numeric(out[col], errors="coerce")
            if val.get("min") is not None and val.get("min") != "":
                out = out[num >= float(val["min"])]
            if val.get("max") is not None and val.get("max") != "":
                out = out[num <= float(val["max"])]
        elif ftype == "date_range" and isinstance(val, dict):
            dt = pd.to_datetime(out[col], errors="coerce")
            if val.get("from"):
                out = out[dt >= pd.to_datetime(val["from"])]
            if val.get("to"):
                out = out[dt <= pd.to_datetime(val["to"])]
    return out


def _aggregate_series(s: pd.Series, agg: str) -> float:
    agg = (agg or "sum").lower()
    if agg == "count":
        return float(s.notna().sum())
    if agg == "distinct_count":
        return float(s.nunique(dropna=True))
    num = pd.to_numeric(s, errors="coerce").dropna()
    if num.empty:
        return 0.0
    if agg == "avg":
        return float(num.mean())
    if agg == "min":
        return float(num.min())
    if agg == "max":
        return float(num.max())
    return float(num.sum())


def run_chart_query(
    df: pd.DataFrame,
    config: dict,
    filters: list[dict] | None = None,
    measures_map: dict[str, str] | None = None,
) -> dict:
    """
    Execute server-side aggregation and return Plotly-compatible traces, layout, and tabular data.
    """
    filtered = apply_bi_filters(df, filters)
    chart_type = (config.get("chart_type") or "column").lower()
    x_col = config.get("x_column")
    y_col = config.get("y_column")
    cat_col = config.get("category_column") or config.get("legend_column")
    size_col = config.get("size_column")
    agg = (config.get("aggregation") or "sum").lower()
    top_n = int(config.get("top_n") or 0)
    measure_name = config.get("measure_name")

    if filtered.empty:
        return {"traces": [], "layout": {"title": config.get("title", "No Data")}, "rows": [], "kpi_value": 0}

    # Custom IQ Expression measure
    if measure_name and measures_map and measure_name in measures_map:
        expr = measures_map[measure_name]
        if not x_col or x_col not in filtered.columns:
            val = evaluate_expression(expr, filtered)
            scalar = float(val.iloc[0]) if isinstance(val, pd.Series) else float(val)
            return {
                "traces": [{"type": "indicator", "mode": "number", "value": round(scalar, 2)}],
                "layout": {"title": config.get("title", measure_name)},
                "kpi_value": round(scalar, 2),
                "rows": [{measure_name: round(scalar, 2)}],
            }

    # KPI Card / Gauge
    if chart_type in {"kpi", "gauge"}:
        if y_col and y_col in filtered.columns:
            val = _aggregate_series(filtered[y_col], agg)
        else:
            val = float(len(filtered))
        val_r = round(val, 2)
        if chart_type == "gauge":
            trace = {
                "type": "indicator",
                "mode": "gauge+number",
                "value": val_r,
                "gauge": {"axis": {"range": [0, max(val_r * 1.4, 10)]}},
            }
        else:
            trace = {"type": "indicator", "mode": "number", "value": val_r}
        return {
            "traces": [trace],
            "layout": {"title": config.get("title", "KPI")},
            "kpi_value": val_r,
            "rows": [{"metric": config.get("title", "KPI"), "value": val_r}],
        }

    # Table
    if chart_type == "table":
        cols = [c for c in (config.get("columns") or list(filtered.columns)[:8]) if c in filtered.columns]
        sub = filtered[cols].head(200).fillna("")
        return {
            "traces": [],
            "columns": cols,
            "rows": sub.to_dict(orient="records"),
            "layout": {"title": config.get("title", "Data Table")},
        }

    # Geographic Map (Leaflet lat/lon)
    if chart_type == "map":
        lat_col = config.get("lat_column") or x_col
        lon_col = config.get("lon_column") or y_col
        if lat_col not in filtered.columns or lon_col not in filtered.columns:
            raise ValueError("Map requires valid latitude and longitude columns.")
        pts = filtered[[lat_col, lon_col] + ([cat_col] if cat_col in filtered.columns else [])].dropna().head(500)
        markers = [
            {
                "lat": float(r[lat_col]),
                "lon": float(r[lon_col]),
                "label": str(r[cat_col]) if cat_col and cat_col in pts.columns else "Point",
            }
            for _, r in pts.iterrows()
        ]
        return {"traces": [], "markers": markers, "rows": markers, "layout": {"title": config.get("title", "Map")}}

    # Histogram / Box
    if chart_type == "histogram" and x_col in filtered.columns:
        vals = pd.to_numeric(filtered[x_col], errors="coerce").dropna().tolist()
        return {
            "traces": [{"type": "histogram", "x": vals, "name": x_col, "marker": {"color": "#3454D1"}}],
            "layout": {"title": config.get("title", f"Distribution of {x_col}"), "xaxis": {"title": x_col}},
            "rows": [],
        }

    if chart_type == "box" and y_col in filtered.columns:
        vals = pd.to_numeric(filtered[y_col], errors="coerce").dropna().tolist()
        x_vals = filtered[x_col].astype(str).tolist() if x_col and x_col in filtered.columns else None
        trace = {"type": "box", "y": vals, "name": y_col, "marker": {"color": "#3454D1"}}
        if x_vals:
            trace["x"] = x_vals
        return {"traces": [trace], "layout": {"title": config.get("title", y_col)}, "rows": []}

    # Scatter / Bubble
    if chart_type in {"scatter", "bubble"} and x_col in filtered.columns and y_col in filtered.columns:
        sub = filtered[[x_col, y_col] + ([size_col] if size_col in filtered.columns else [])].dropna().head(500)
        marker = {"color": "#3454D1", "size": 8}
        if chart_type == "bubble" and size_col and size_col in sub.columns:
            s_vals = pd.to_numeric(sub[size_col], errors="coerce").fillna(1)
            mx = max(float(s_vals.max()), 1.0)
            marker["size"] = (s_vals / mx * 32 + 6).tolist()
        return {
            "traces": [
                {
                    "type": "scatter",
                    "mode": "markers",
                    "x": pd.to_numeric(sub[x_col], errors="coerce").tolist(),
                    "y": pd.to_numeric(sub[y_col], errors="coerce").tolist(),
                    "marker": marker,
                    "name": f"{y_col} vs {x_col}",
                }
            ],
            "layout": {"title": config.get("title", f"{y_col} vs {x_col}"), "xaxis": {"title": x_col}, "yaxis": {"title": y_col}},
            "rows": sub.head(100).to_dict(orient="records"),
        }

    if not x_col or x_col not in filtered.columns:
        raise ValueError("Please select a valid X-axis / Category column.")

    # Matrix / Heatmap
    if chart_type in {"heatmap", "matrix"} and cat_col and cat_col in filtered.columns and y_col in filtered.columns:
        piv = filtered.pivot_table(index=x_col, columns=cat_col, values=y_col, aggfunc=agg if agg != "avg" else "mean", fill_value=0)
        return {
            "traces": [
                {
                    "type": "heatmap",
                    "x": [str(c) for c in piv.columns],
                    "y": [str(i) for i in piv.index],
                    "z": piv.values.tolist(),
                    "colorscale": "Blues",
                }
            ],
            "layout": {"title": config.get("title", f"{y_col} by {x_col} & {cat_col}")},
            "rows": piv.reset_index().to_dict(orient="records"),
        }

    # Grouped / Stacked series
    if cat_col and cat_col in filtered.columns and chart_type in {"stacked_bar", "grouped_bar", "line", "area"}:
        traces = []
        for cat_val, grp in filtered.groupby(cat_col):
            agg_df = _group_agg(grp, x_col, y_col, agg, top_n=top_n)
            trace = {
                "x": agg_df[x_col].astype(str).tolist(),
                "y": agg_df["value"].tolist(),
                "name": str(cat_val),
                "type": "bar" if "bar" in chart_type else "scatter",
            }
            if chart_type in {"line", "area"}:
                trace["mode"] = "lines+markers"
            if chart_type == "area":
                trace["fill"] = "tozeroy"
            traces.append(trace)
        layout = {"title": config.get("title", f"{y_col or 'Count'} by {x_col}")}
        if chart_type == "stacked_bar":
            layout["barmode"] = "stack"
        elif chart_type == "grouped_bar":
            layout["barmode"] = "group"
        return {"traces": traces, "layout": layout, "rows": []}

    # Standard 1-series aggregation
    agg_df = _group_agg(filtered, x_col, y_col, agg, top_n=top_n)
    xs = agg_df[x_col].astype(str).tolist()
    ys = agg_df["value"].tolist()
    rows = agg_df.to_dict(orient="records")

    if chart_type in {"pie", "donut"}:
        trace = {"type": "pie", "labels": xs, "values": ys, "hole": 0.45 if chart_type == "donut" else 0.0}
    elif chart_type == "bar":
        trace = {"type": "bar", "orientation": "h", "y": xs[::-1], "x": ys[::-1], "marker": {"color": "#3454D1"}}
    elif chart_type == "line":
        trace = {"type": "scatter", "mode": "lines+markers", "x": xs, "y": ys, "line": {"color": "#3454D1"}}
    elif chart_type == "area":
        trace = {"type": "scatter", "mode": "lines", "fill": "tozeroy", "x": xs, "y": ys, "line": {"color": "#3454D1"}}
    elif chart_type == "treemap":
        trace = {"type": "treemap", "labels": xs, "parents": [""] * len(xs), "values": ys}
    elif chart_type == "waterfall":
        trace = {"type": "waterfall", "x": xs, "y": ys}
    elif chart_type == "funnel":
        trace = {"type": "funnel", "y": xs, "x": ys}
    else:  # column
        trace = {"type": "bar", "x": xs, "y": ys, "marker": {"color": "#3454D1"}}

    return {
        "traces": [trace],
        "layout": {"title": config.get("title", f"{y_col or 'Count'} by {x_col}"), "xaxis": {"title": x_col}},
        "rows": rows,
    }


def _group_agg(df: pd.DataFrame, x_col: str, y_col: str | None, agg: str, top_n: int = 0) -> pd.DataFrame:
    if not y_col or y_col not in df.columns or agg == "count":
        res = df.groupby(x_col, dropna=False).size().reset_index(name="value")
    elif agg == "distinct_count":
        res = df.groupby(x_col, dropna=False)[y_col].nunique().reset_index(name="value")
    else:
        fn_map = {"sum": "sum", "avg": "mean", "min": "min", "max": "max"}
        tmp = df.copy()
        tmp[y_col] = pd.to_numeric(tmp[y_col], errors="coerce")
        res = tmp.groupby(x_col, dropna=False)[y_col].agg(fn_map.get(agg, "sum")).reset_index(name="value")

    res["value"] = res["value"].fillna(0).round(2)
    res = res.sort_values(by="value", ascending=False)
    if top_n > 0:
        res = res.head(top_n)
    return res


def recommend_charts(schema: list[dict]) -> list[dict]:
    """Recommend charts based on detected column types."""
    nums = [c["name"] for c in schema if c["logical_type"] == "numeric"]
    cats = [c["name"] for c in schema if c["logical_type"] == "text"]
    dates = [c["name"] for c in schema if c["logical_type"] == "datetime"]

    recs = []
    if cats and nums:
        recs.append({"chart_type": "column", "x_column": cats[0], "y_column": nums[0], "aggregation": "sum", "title": f"{nums[0]} by {cats[0]}"})
        recs.append({"chart_type": "donut", "x_column": cats[0], "y_column": nums[0], "aggregation": "sum", "title": f"{nums[0]} Share by {cats[0]}"})
    if dates and nums:
        recs.append({"chart_type": "line", "x_column": dates[0], "y_column": nums[0], "aggregation": "sum", "title": f"{nums[0]} Trend"})
    if len(nums) >= 2:
        recs.append({"chart_type": "scatter", "x_column": nums[0], "y_column": nums[1], "title": f"{nums[1]} vs {nums[0]}"})
    if nums:
        recs.append({"chart_type": "histogram", "x_column": nums[0], "title": f"Distribution of {nums[0]}"})
    return recs
