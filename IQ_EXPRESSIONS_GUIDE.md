# IQ Expressions Guide

IQ Expressions is a restricted analytical expression language parsed safely with Lark (never Python `eval`/`exec`).

- **Aggregations**: `SUM([Col])`, `AVG([Col])`, `MIN([Col])`, `MAX([Col])`, `COUNT([Col])`, `DISTINCTCOUNT([Col])`
- **Math**: `DIVIDE(num, den, alt)`, `ROUND(x, digits)`, `ABS(x)`, `SQRT(x)`
- **Conditional**: `IF(cond, then_val, else_val)`, `CASE(expr, v1, r1, ..., default)`, `AND(a, b)`, `OR(a, b)`
- **Date**: `YEAR([Date])`, `MONTH([Date])`, `DAY([Date])`, `DATE_DIFF([Start], [End])`
- **Window / Analytical**: `RUNNING_TOTAL([Col])`, `MOVING_AVG([Col], window)`, `RANK([Col])`, `PCT_OF_TOTAL([Col])`, `MOM_GROWTH([Col])`, `YOY_GROWTH([Col])`
