import numpy as np
import pandas as pd


def apply_transformation_steps(
    df: pd.DataFrame,
    steps: list[dict],
    extra_tables: dict[str, pd.DataFrame] | None = None,
) -> pd.DataFrame:
    """
    Apply Power Query-style transformation steps deterministically without mutating input df.
    """
    out = df.copy()
    extra_tables = extra_tables or {}

    for step in steps:
        op = step.get("op")
        params = step.get("params") or {}

        if op == "remove_columns":
            cols = [c for c in (params.get("columns") or []) if c in out.columns]
            if cols:
                out = out.drop(columns=cols)

        elif op == "remove_rows":
            n = int(params.get("top_n", 0))
            if n > 0:
                out = out.iloc[n:].reset_index(drop=True)

        elif op == "remove_duplicates":
            subset = [c for c in (params.get("columns") or []) if c in out.columns]
            out = out.drop_duplicates(subset=subset or None).reset_index(drop=True)

        elif op == "fill_missing":
            col = params.get("column")
            strategy = params.get("strategy", "value")
            if col in out.columns:
                if strategy == "mean" and pd.api.types.is_numeric_dtype(out[col]):
                    out[col] = out[col].fillna(out[col].mean())
                elif strategy == "median" and pd.api.types.is_numeric_dtype(out[col]):
                    out[col] = out[col].fillna(out[col].median())
                elif strategy == "ffill":
                    out[col] = out[col].ffill()
                else:
                    out[col] = out[col].fillna(params.get("value", ""))

        elif op == "replace_values":
            col = params.get("column")
            if col in out.columns:
                out[col] = out[col].replace(params.get("old"), params.get("new"))

        elif op == "rename_column":
            old_c = params.get("old")
            new_c = params.get("new")
            if old_c in out.columns and new_c:
                out = out.rename(columns={old_c: new_c})

        elif op == "change_type":
            col = params.get("column")
            target = params.get("target_type", "text")
            if col in out.columns:
                if target == "numeric":
                    out[col] = pd.to_numeric(out[col], errors="coerce")
                elif target == "datetime":
                    out[col] = pd.to_datetime(out[col], errors="coerce")
                elif target == "boolean":
                    out[col] = out[col].astype(bool)
                else:
                    out[col] = out[col].astype(str)

        elif op == "split_column":
            col = params.get("column")
            delim = params.get("delimiter", ",")
            into = params.get("into") or []
            if col in out.columns and delim:
                parts = out[col].astype(str).str.split(delim, n=max(len(into) - 1, 1), expand=True)
                for idx in range(parts.shape[1]):
                    cname = into[idx] if idx < len(into) else f"{col}_{idx + 1}"
                    out[cname] = parts[idx]

        elif op == "merge_columns":
            cols = [c for c in (params.get("columns") or []) if c in out.columns]
            sep = params.get("separator", " ")
            new_col = params.get("new_column", "merged")
            if cols:
                out[new_col] = out[cols].astype(str).agg(sep.join, axis=1)

        elif op == "filter_rows":
            col = params.get("column")
            cond = params.get("operator", "eq")
            val = params.get("value")
            if col in out.columns:
                if cond == "eq":
                    out = out[out[col].astype(str) == str(val)]
                elif cond == "neq":
                    out = out[out[col].astype(str) != str(val)]
                elif cond == "contains":
                    out = out[out[col].astype(str).str.contains(str(val), case=False, na=False)]
                elif cond == "gt":
                    out = out[pd.to_numeric(out[col], errors="coerce") > float(val)]
                elif cond == "lt":
                    out = out[pd.to_numeric(out[col], errors="coerce") < float(val)]
                elif cond == "not_null":
                    out = out[out[col].notna()]
                out = out.reset_index(drop=True)

        elif op == "sort_rows":
            col = params.get("column")
            asc = bool(params.get("ascending", True))
            if col in out.columns:
                out = out.sort_values(by=col, ascending=asc).reset_index(drop=True)

        elif op == "group_by":
            by_cols = [c for c in (params.get("group_columns") or []) if c in out.columns]
            agg_col = params.get("agg_column")
            agg_fn = params.get("agg_func", "sum")
            if by_cols and agg_col in out.columns:
                fn_map = {"sum": "sum", "avg": "mean", "min": "min", "max": "max", "count": "count"}
                out = (
                    out.groupby(by_cols, dropna=False)[agg_col]
                    .agg(fn_map.get(agg_fn, "sum"))
                    .reset_index()
                )

        elif op == "pivot":
            idx_c = params.get("index")
            col_c = params.get("columns")
            val_c = params.get("values")
            if idx_c in out.columns and col_c in out.columns and val_c in out.columns:
                out = out.pivot_table(
                    index=idx_c, columns=col_c, values=val_c, aggfunc="sum", fill_value=0
                ).reset_index()
                out.columns = [str(c) for c in out.columns]

        elif op == "unpivot":
            id_vars = [c for c in (params.get("id_columns") or []) if c in out.columns]
            val_vars = [c for c in (params.get("value_columns") or []) if c in out.columns]
            if val_vars:
                out = out.melt(
                    id_vars=id_vars,
                    value_vars=val_vars,
                    var_name=params.get("var_name", "attribute"),
                    value_name=params.get("value_name", "value"),
                )

        elif op == "conditional_column":
            new_col = params.get("new_column", "flag")
            col = params.get("column")
            op_type = params.get("operator", "gt")
            threshold = params.get("value")
            if col in out.columns:
                if op_type == "gt":
                    cond_mask = pd.to_numeric(out[col], errors="coerce") > float(threshold)
                elif op_type == "lt":
                    cond_mask = pd.to_numeric(out[col], errors="coerce") < float(threshold)
                else:
                    cond_mask = out[col].astype(str) == str(threshold)
                out[new_col] = np.where(
                    cond_mask, params.get("then_value", "True"), params.get("else_value", "False")
                )

        elif op == "date_extract":
            col = params.get("column")
            part = params.get("part", "year")
            new_col = params.get("new_column", f"{col}_{part}")
            if col in out.columns:
                dt = pd.to_datetime(out[col], errors="coerce")
                if part == "year":
                    out[new_col] = dt.dt.year
                elif part == "month":
                    out[new_col] = dt.dt.month
                elif part == "day":
                    out[new_col] = dt.dt.day
                elif part == "quarter":
                    out[new_col] = dt.dt.quarter

        elif op == "string_transform":
            col = params.get("column")
            mode = params.get("mode", "trim")
            if col in out.columns:
                s = out[col].astype(str)
                if mode == "upper":
                    out[col] = s.str.upper()
                elif mode == "lower":
                    out[col] = s.str.lower()
                else:
                    out[col] = s.str.strip()

        elif op == "append_table":
            other_id = params.get("other_dataset_id")
            if other_id in extra_tables:
                out = pd.concat([out, extra_tables[other_id]], ignore_index=True)

        elif op == "merge_table":
            other_id = params.get("other_dataset_id")
            left_on = params.get("left_on")
            right_on = params.get("right_on")
            how = params.get("how", "left")
            if other_id in extra_tables and left_on in out.columns:
                right_df = extra_tables[other_id]
                if right_on in right_df.columns:
                    out = out.merge(right_df, left_on=left_on, right_on=right_on, how=how, suffixes=("", "_right"))

    return out
