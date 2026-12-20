"""A tiny, safe expression calculator.

The LLM *plans* calculations as expressions; this module *executes* them with
plain Python, so every number in an answer is exact. Only whitelisted
functions and + - * / are allowed (parsed with `ast`, never `eval`).
"""
from __future__ import annotations

import ast
import statistics
from datetime import date
from typing import Any, Callable


class CalcError(ValueError):
    pass


def _nums(values: Any) -> list[float]:
    if values is None:
        return []
    if not isinstance(values, (list, tuple)):
        raise CalcError("expected a list")
    return [float(v) for v in values if isinstance(v, (int, float)) and not isinstance(v, bool)]


def _need(*args: Any) -> bool:
    return all(a is not None for a in args)


def _pairs(months: Any, values: Any) -> list[tuple[str, float]]:
    return [(m, float(v)) for m, v in zip(months or [], values or []) if m and isinstance(v, (int, float))]


def _f_mean(xs):  # noqa: ANN001
    n = _nums(xs)
    return statistics.fmean(n) if n else None


def _f_median(xs):  # noqa: ANN001
    n = _nums(xs)
    return statistics.median(n) if n else None


def _f_sum(xs):  # noqa: ANN001
    return sum(_nums(xs))


def _f_min(*a):  # noqa: ANN001,ANN002
    n = _nums(a[0]) if len(a) == 1 else _nums(list(a))
    return min(n) if n else None


def _f_max(*a):  # noqa: ANN001,ANN002
    n = _nums(a[0]) if len(a) == 1 else _nums(list(a))
    return max(n) if n else None


def _f_len(xs):  # noqa: ANN001
    return len(xs or [])


def _f_count_above(xs, x):  # noqa: ANN001
    return sum(1 for v in _nums(xs) if v > x) if _need(x) else None


def _f_count_below(xs, x):  # noqa: ANN001
    return sum(1 for v in _nums(xs) if v < x) if _need(x) else None


def _f_count_between(xs, lo, hi):  # noqa: ANN001
    return sum(1 for v in _nums(xs) if lo <= v <= hi) if _need(lo, hi) else None


def _f_pct(part, whole):  # noqa: ANN001
    return part / whole * 100 if _need(part, whole) and whole else None


def _f_pct_change(new, old):  # noqa: ANN001
    return (new - old) / abs(old) * 100 if _need(new, old) and old else None


def _f_safe_div(a, b):  # noqa: ANN001
    return a / b if _need(a, b) and b else None


def _f_round(x, n=0):  # noqa: ANN001
    return round(x, int(n)) if _need(x) else None


def _f_abs(x):  # noqa: ANN001
    return abs(x) if _need(x) else None


def _f_last(xs, n=1):  # noqa: ANN001
    xs = list(xs or [])
    return xs[-int(n):] if int(n) > 1 else (xs[-1] if xs else None)


def _f_first(xs, n=1):  # noqa: ANN001
    xs = list(xs or [])
    return xs[: int(n)] if int(n) > 1 else (xs[0] if xs else None)


def _f_argmax_month(months, values):  # noqa: ANN001
    p = _pairs(months, values)
    return max(p, key=lambda t: t[1])[0] if p else None


def _f_argmin_month(months, values):  # noqa: ANN001
    p = _pairs(months, values)
    return min(p, key=lambda t: t[1])[0] if p else None


def _f_months_above(months, values, x):  # noqa: ANN001
    return [m for m, v in _pairs(months, values) if v > x]


def _f_months_below(months, values, x):  # noqa: ANN001
    return [m for m, v in _pairs(months, values) if v < x]


def _f_value_for_month(months, values, month):  # noqa: ANN001
    for m, v in zip(months or [], values or []):
        if m == month:
            return v
    return None


def _f_days_between(a, b):  # noqa: ANN001
    if not _need(a, b):
        return None
    return (date.fromisoformat(str(b)) - date.fromisoformat(str(a))).days


def _f_linear_forecast(xs, steps=1):  # noqa: ANN001
    """Least-squares straight line through the values, projected `steps` ahead."""
    n = _nums(xs)
    if len(n) < 3:
        return None
    k = len(n)
    mx, my = (k - 1) / 2, statistics.fmean(n)
    den = sum((i - mx) ** 2 for i in range(k))
    slope = sum((i - mx) * (v - my) for i, v in enumerate(n)) / den if den else 0
    return my + slope * ((k - 1 + steps) - mx)


FUNCTIONS: dict[str, Callable[..., Any]] = {
    "mean": _f_mean, "avg": _f_mean, "average": _f_mean, "median": _f_median, "sum": _f_sum,
    "min": _f_min, "max": _f_max, "len": _f_len, "count": _f_len,
    "count_above": _f_count_above, "count_below": _f_count_below, "count_between": _f_count_between,
    "pct": _f_pct, "pct_change": _f_pct_change, "safe_div": _f_safe_div, "round": _f_round, "abs": _f_abs,
    "last": _f_last, "first": _f_first, "argmax_month": _f_argmax_month, "argmin_month": _f_argmin_month,
    "months_above": _f_months_above, "months_below": _f_months_below,
    "value_for_month": _f_value_for_month, "days_between": _f_days_between,
    "linear_forecast": _f_linear_forecast,
}


def evaluate(expr: str, variables: dict[str, Any]) -> Any:
    try:
        tree = ast.parse(expr.strip(), mode="eval")
    except SyntaxError as exc:
        raise CalcError(f"syntax error: {exc.msg}") from exc
    return _eval(tree.body, variables)


def _eval(node: ast.AST, env: dict[str, Any]) -> Any:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float, str)) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.Constant) and node.value is None:
        return None
    if isinstance(node, ast.Name):
        if node.id not in env:
            raise CalcError(f"unknown variable '{node.id}'")
        return env[node.id]
    if isinstance(node, ast.List):
        return [_eval(e, env) for e in node.elts]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        v = _eval(node.operand, env)
        if v is None:
            return None
        return -v if isinstance(node.op, ast.USub) else v
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
        a, b = _eval(node.left, env), _eval(node.right, env)
        if a is None or b is None:
            return None
        if isinstance(node.op, ast.Add):
            return a + b
        if isinstance(node.op, ast.Sub):
            return a - b
        if isinstance(node.op, ast.Mult):
            return a * b
        return a / b if b else None
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
        fn = FUNCTIONS.get(node.func.id)
        if fn is None:
            raise CalcError(f"function '{node.func.id}' is not allowed")
        return fn(*[_eval(a, env) for a in node.args])
    raise CalcError(f"'{ast.dump(node)[:40]}' is not allowed")


def tidy(value: Any) -> Any:
    """Round floats for display without losing meaningful precision."""
    if isinstance(value, float):
        return int(value) if value.is_integer() else round(value, 2)
    if isinstance(value, list):
        return [tidy(v) for v in value]
    return value
