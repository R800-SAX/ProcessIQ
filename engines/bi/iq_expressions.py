import numpy as np
import pandas as pd
from lark import Lark, Transformer, exceptions

IQ_GRAMMAR = r"""
    ?start: expr

    ?expr: or_expr

    ?or_expr: and_expr
            | or_expr ("OR"i | "||") and_expr -> or_op

    ?and_expr: cmp_expr
             | and_expr ("AND"i | "&&") cmp_expr -> and_op

    ?cmp_expr: arith_expr
             | arith_expr "=" arith_expr  -> eq
             | arith_expr "!=" arith_expr -> neq
             | arith_expr ">" arith_expr  -> gt
             | arith_expr "<" arith_expr  -> lt
             | arith_expr ">=" arith_expr -> gte
             | arith_expr "<=" arith_expr -> lte

    ?arith_expr: term
               | arith_expr "+" term -> add
               | arith_expr "-" term -> sub

    ?term: factor
         | term "*" factor -> mul
         | term "/" factor -> div

    ?factor: "-" factor -> neg
           | atom

    ?atom: NUMBER           -> number
         | STRING           -> string
         | FUNC_NAME "(" [arg_list] ")" -> func_call
         | "[" COL_NAME "]" -> col_ref
         | "(" expr ")"

    arg_list: expr ("," expr)*

    FUNC_NAME: /[A-Za-z_][A-Za-z0-9_]*/
    COL_NAME: /[^\[\]]+/
    STRING: /"[^"]*"|'[^']*'/
    NUMBER: /\d+(\.\d+)?/

    %import common.WS
    %ignore WS
"""

_PARSER = Lark(IQ_GRAMMAR, parser="lalr")

SUPPORTED_FUNCTIONS = {
    "SUM",
    "AVG",
    "MIN",
    "MAX",
    "COUNT",
    "DISTINCTCOUNT",
    "DIVIDE",
    "ROUND",
    "ABS",
    "SQRT",
    "IF",
    "CASE",
    "AND",
    "OR",
    "YEAR",
    "MONTH",
    "DAY",
    "DATE_DIFF",
    "RUNNING_TOTAL",
    "MOVING_AVG",
    "RANK",
    "PCT_OF_TOTAL",
    "MOM_GROWTH",
    "YOY_GROWTH",
}


class _IQEvaluator(Transformer):
    def __init__(self, df: pd.DataFrame):
        super().__init__()
        self.df = df

    def number(self, items):
        val = str(items[0])
        return float(val) if "." in val else int(val)

    def string(self, items):
        return str(items[0])[1:-1]

    def col_ref(self, items):
        col = str(items[0]).strip()
        if col not in self.df.columns:
            raise ValueError(f"Unknown column '[{col}]'.")
        return self.df[col]

    def neg(self, items):
        return -items[0]

    def add(self, items):
        return items[0] + items[1]

    def sub(self, items):
        return items[0] - items[1]

    def mul(self, items):
        return items[0] * items[1]

    def div(self, items):
        denom = items[1]
        if isinstance(denom, (int, float)):
            return np.nan if denom == 0 else items[0] / denom
        return items[0] / denom.replace(0, np.nan)

    def eq(self, items):
        return items[0] == items[1]

    def neq(self, items):
        return items[0] != items[1]

    def gt(self, items):
        return items[0] > items[1]

    def lt(self, items):
        return items[0] < items[1]

    def gte(self, items):
        return items[0] >= items[1]

    def lte(self, items):
        return items[0] <= items[1]

    def and_op(self, items):
        return items[0] & items[1]

    def or_op(self, items):
        return items[0] | items[1]

    def arg_list(self, items):
        return list(items)

    def func_call(self, items):
        fn = str(items[0]).upper()
        args = items[1] if len(items) > 1 and isinstance(items[1], list) else []
        if fn not in SUPPORTED_FUNCTIONS:
            raise ValueError(f"Unsupported IQ function '{fn}'.")

        if fn == "SUM":
            return float(pd.to_numeric(args[0], errors="coerce").sum())
        if fn == "AVG":
            return float(pd.to_numeric(args[0], errors="coerce").mean())
        if fn == "MIN":
            return float(pd.to_numeric(args[0], errors="coerce").min())
        if fn == "MAX":
            return float(pd.to_numeric(args[0], errors="coerce").max())
        if fn == "COUNT":
            return int(args[0].notna().sum()) if isinstance(args[0], pd.Series) else 1
        if fn == "DISTINCTCOUNT":
            return int(args[0].nunique(dropna=True)) if isinstance(args[0], pd.Series) else 1
        if fn == "DIVIDE":
            num, den = args[0], args[1]
            alt = args[2] if len(args) > 2 else 0.0
            if isinstance(den, (int, float)):
                return alt if den == 0 else num / den
            res = num / den.replace(0, np.nan)
            return res.fillna(alt)
        if fn == "ROUND":
            digits = int(args[1]) if len(args) > 1 else 0
            return np.round(args[0], digits)
        if fn == "ABS":
            return np.abs(args[0])
        if fn == "SQRT":
            return np.sqrt(np.maximum(args[0], 0))
        if fn == "IF":
            return np.where(args[0], args[1], args[2])
        if fn == "AND":
            return args[0] & args[1]
        if fn == "OR":
            return args[0] | args[1]
        if fn == "CASE":
            target = args[0]
            default = args[-1] if len(args) % 2 == 0 else None
            pairs = args[1:-1] if default is not None else args[1:]
            res = pd.Series([default] * len(self.df))
            for i in range(0, len(pairs), 2):
                res = np.where(target == pairs[i], pairs[i + 1], res)
            return res
        if fn == "YEAR":
            return pd.to_datetime(args[0], errors="coerce").dt.year
        if fn == "MONTH":
            return pd.to_datetime(args[0], errors="coerce").dt.month
        if fn == "DAY":
            return pd.to_datetime(args[0], errors="coerce").dt.day
        if fn == "DATE_DIFF":
            d1 = pd.to_datetime(args[0], errors="coerce")
            d2 = pd.to_datetime(args[1], errors="coerce")
            return (d2 - d1).dt.total_seconds() / 86400.0
        if fn == "RUNNING_TOTAL":
            return pd.to_numeric(args[0], errors="coerce").fillna(0).cumsum()
        if fn == "MOVING_AVG":
            win = int(args[1]) if len(args) > 1 else 3
            return pd.to_numeric(args[0], errors="coerce").rolling(window=max(win, 1), min_periods=1).mean()
        if fn == "RANK":
            return pd.to_numeric(args[0], errors="coerce").rank(ascending=False, method="min")
        if fn == "PCT_OF_TOTAL":
            s = pd.to_numeric(args[0], errors="coerce").fillna(0)
            tot = s.sum()
            return (s / tot * 100.0) if tot != 0 else s * 0.0
        if fn in {"MOM_GROWTH", "YOY_GROWTH"}:
            vals = pd.to_numeric(args[0], errors="coerce").fillna(0)
            periods = 1 if fn == "MOM_GROWTH" else 12
            return vals.pct_change(periods=periods).fillna(0.0) * 100.0
        raise ValueError(f"Unhandled function '{fn}'.")


def validate_expression(expression: str, available_columns: list[str] | None = None) -> dict:
    """Validate syntax and column/function references without executing arbitrary code."""
    try:
        tree = _PARSER.parse(expression)
    except exceptions.LarkError as exc:
        return {"valid": False, "error": f"Syntax error: {exc}"}

    for tok in tree.scan_values(lambda v: getattr(v, "type", None) == "FUNC_NAME"):
        if str(tok).upper() not in SUPPORTED_FUNCTIONS:
            return {"valid": False, "error": f"Unsupported function '{tok}'."}

    if available_columns is not None:
        col_set = set(available_columns)
        for tok in tree.scan_values(lambda v: getattr(v, "type", None) == "COL_NAME"):
            if str(tok).strip() not in col_set:
                return {"valid": False, "error": f"Unknown column '[{tok}]'."}

    return {"valid": True}


def evaluate_expression(expression: str, df: pd.DataFrame):
    """Safely evaluate an IQ Expression against a DataFrame."""
    val_res = validate_expression(expression, list(df.columns))
    if not val_res["valid"]:
        raise ValueError(val_res["error"])
    tree = _PARSER.parse(expression)
    result = _IQEvaluator(df).transform(tree)
    if isinstance(result, (pd.Series, np.ndarray)):
        return pd.Series(result, index=df.index)
    return result
