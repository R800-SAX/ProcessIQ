import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.preprocessing import StandardScaler
from statsmodels.tsa.holtwinters import SimpleExpSmoothing


def run_advanced_analytics(df: pd.DataFrame, config: dict) -> dict:
    """
    Run descriptive statistics, correlation, Pareto/ABC classification, KMeans segmentation,
    or exponential smoothing forecasting on an authorized BI dataset.
    """
    analysis_type = (config.get("analysis_type") or "descriptive").lower()

    if analysis_type == "descriptive":
        num_df = df.select_dtypes(include=[np.number])
        if num_df.empty:
            return {"analysis_type": "descriptive", "columns": [], "note": "No numeric columns found."}
        desc = num_df.describe().round(3).to_dict()
        return {"analysis_type": "descriptive", "stats": desc}

    if analysis_type == "correlation":
        num_df = df.select_dtypes(include=[np.number]).dropna(axis=1, how="all")
        if num_df.shape[1] < 2:
            return {"analysis_type": "correlation", "note": "Requires at least 2 numeric columns."}
        corr = num_df.corr().round(3).fillna(0)
        return {
            "analysis_type": "correlation",
            "columns": list(corr.columns),
            "matrix": corr.values.tolist(),
        }

    if analysis_type == "pareto":
        cat_col = config.get("category_column")
        val_col = config.get("value_column")
        if cat_col not in df.columns or val_col not in df.columns:
            raise ValueError("Pareto/ABC requires valid category_column and value_column.")
        grp = (
            df.assign(**{val_col: pd.to_numeric(df[val_col], errors="coerce").fillna(0)})
            .groupby(cat_col)[val_col]
            .sum()
            .sort_values(ascending=False)
            .reset_index()
        )
        total = float(grp[val_col].sum()) or 1.0
        grp["cum_pct"] = (grp[val_col].cumsum() / total * 100.0).round(2)
        grp["abc_class"] = np.where(grp["cum_pct"] <= 80.0, "A", np.where(grp["cum_pct"] <= 95.0, "B", "C"))
        return {"analysis_type": "pareto", "rows": grp.head(100).to_dict(orient="records")}

    if analysis_type == "segmentation":
        cols = [c for c in (config.get("feature_columns") or []) if c in df.columns]
        k = min(max(int(config.get("clusters", 3)), 2), 8)
        sub = df[cols].apply(pd.to_numeric, errors="coerce").dropna()
        if len(sub) < k * 5 or len(cols) < 2:
            raise ValueError("Segmentation requires at least 2 numeric columns and sufficient rows.")
        X = StandardScaler().fit_transform(sub)
        km = KMeans(n_clusters=k, random_state=42, n_init=10)
        labels = km.fit_predict(X)
        sub = sub.copy()
        sub["cluster"] = labels
        summary = sub.groupby("cluster").agg(["count", "mean"]).round(2)
        summary.columns = [f"{a}_{b}" for a, b in summary.columns]
        return {
            "analysis_type": "segmentation",
            "k": k,
            "rows_clustered": len(sub),
            "summary": summary.reset_index().to_dict(orient="records"),
            "caveat": "KMeans clusters reflect Euclidean proximity on standardized numeric features.",
        }

    if analysis_type == "forecast":
        date_col = config.get("date_column")
        val_col = config.get("value_column")
        horizon = min(max(int(config.get("horizon", 6)), 1), 24)
        if date_col not in df.columns or val_col not in df.columns:
            raise ValueError("Forecast requires valid date_column and value_column.")
        tmp = df[[date_col, val_col]].copy()
        tmp[date_col] = pd.to_datetime(tmp[date_col], errors="coerce")
        tmp[val_col] = pd.to_numeric(tmp[val_col], errors="coerce")
        tmp = tmp.dropna().sort_values(date_col)
        series = tmp.set_index(date_col)[val_col].resample("ME").sum()
        if len(series) < 4:
            raise ValueError("Requires at least 4 monthly periods for forecasting.")
        model = SimpleExpSmoothing(series, initialization_method="estimated").fit()
        fc = model.forecast(horizon)
        return {
            "analysis_type": "forecast",
            "history": [{"period": idx.strftime("%Y-%m"), "value": round(float(v), 2)} for idx, v in series.items()],
            "forecast": [{"period": idx.strftime("%Y-%m"), "value": round(float(v), 2)} for idx, v in fc.items()],
            "caveat": "Simple Exponential Smoothing assumes stable level without external shock variables.",
        }

    raise ValueError(f"Unsupported analysis_type: {analysis_type}")
