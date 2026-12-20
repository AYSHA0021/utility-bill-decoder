"""Turn an extraction result into (a) named variables for the calculator and
(b) a compact, PII-free fact sheet for the answering prompt."""
from __future__ import annotations

import json
from datetime import date
from typing import Any

from .calc import evaluate, tidy

MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August",
               "September", "October", "November", "December"]


def month_label(m: str | None) -> str | None:
    if not m:
        return None
    y, mo = m.split("-")
    return f"{MONTH_NAMES[int(mo) - 1]} {y}"


def _sum_type(items: list[dict[str, Any]], kind: str) -> float | None:
    vals = [i["amount"] for i in items if i["type"] == kind]
    return round(sum(vals), 2) if vals else None


def _shift_month(m: str, delta: int) -> str:
    y, mo = map(int, m.split("-"))
    idx = y * 12 + (mo - 1) + delta
    return f"{idx // 12:04d}-{idx % 12 + 1:02d}"


def build_variables(result: dict[str, Any]) -> dict[str, Any]:
    l1, ex = result["level1"], result.get("extras") or {}
    charges, taxes = l1.get("charges") or [], l1.get("taxes") or []
    bm = l1.get("bill_month")
    units = l1.get("units_consumed")

    hist = ex.get("usage_history") or []
    prev_hist = [h for h in hist if h["month"] != bm and (not bm or h["month"] < bm)]
    hm = [h["month"] for h in prev_hist]
    hu = [h["units"] for h in prev_hist]

    all_m, all_u = list(hm), list(hu)
    if bm and units is not None:
        all_m.append(bm)
        all_u.append(units)

    pay, after = l1.get("payable_within_due_date"), l1.get("payable_after_due_date")
    v: dict[str, Any] = {
        "provider": l1.get("provider"), "tariff": l1.get("tariff"), "bill_month": bm,
        "sanctioned_load_kw": l1.get("sanctioned_load_kw"),
        "reading_date": l1.get("reading_date"), "issue_date": l1.get("issue_date"), "due_date": l1.get("due_date"),
        "previous_reading": l1.get("previous_reading"), "current_reading": l1.get("current_reading"),
        "units": units, "current_bill": l1.get("current_bill"),
        "total_charges": l1.get("total_charges"), "total_taxes": l1.get("total_taxes"),
        "arrears": l1.get("arrears"), "payable_within": pay, "payable_after": after,
        "late_payment_extra": (after - pay) if after is not None and pay is not None else None,
        "energy_charges": _sum_type(charges, "energy"), "fixed_charges": _sum_type(charges, "fixed"),
        "fpa": _sum_type(charges, "fpa"), "quarterly_adjustment": _sum_type(charges, "quarterly_adjustment"),
        "surcharges": _sum_type(charges, "surcharge"), "meter_rent": _sum_type(charges, "meter_rent"),
        "subsidy": _sum_type(charges, "subsidy"), "other_charges": _sum_type(charges, "other"),
        "gst": _sum_type(taxes, "gst"), "electricity_duty": _sum_type(taxes, "electricity_duty"),
        "income_tax": _sum_type(taxes, "income_tax"), "municipal_tax": _sum_type(taxes, "municipal_tax"),
        "other_tax": _sum_type(taxes, "other_tax"),
        "charge_line_amounts": [c["amount"] for c in charges], "tax_line_amounts": [t["amount"] for t in taxes],
        "history_months": hm, "history_units": hu,
        "history_bills": [h["bill_amount"] for h in prev_hist],
        "history_payments": [h["payment"] for h in prev_hist],
        "all_months": all_m, "all_units": all_u,
        "previous_month_units": hu[-1] if hu else None,
        "same_month_last_year_units": None,
        "printed_energy_pct": (ex.get("printed_split") or {}).get("energy_pct"),
        "printed_tax_pct": (ex.get("printed_split") or {}).get("tax_pct"),
        "net_metering": bool(ex.get("net_metering")),
        "connected_load_kw": ex.get("connected_load_kw"), "mdi_kw": ex.get("mdi_kw"),
        "today": date.today().isoformat(),
    }
    if bm:
        target = _shift_month(bm, -12)
        v["same_month_last_year_units"] = next((h["units"] for h in hist if h["month"] == target), None)
        nxt = _shift_month(bm, -11)
        v["next_month_last_year_units"] = next((h["units"] for h in hist if h["month"] == nxt), None)
        v["next_month"] = _shift_month(bm, 1)
    else:
        v["next_month_last_year_units"], v["next_month"] = None, None

    # Latest reading for each calendar month (history + current month).
    latest: dict[int, tuple[str, Any]] = {}
    for m, u in zip(all_m, all_u):
        if u is not None:
            latest[int(m[5:7])] = (m, u)
    def season(months: tuple[int, ...]) -> tuple[list[str], list[Any]]:
        got = [latest[k] for k in months if k in latest]
        return [g[0] for g in got], [g[1] for g in got]
    v["summer_months"], v["summer_units"] = season((6, 7, 8))
    v["winter_months"], v["winter_units"] = season((12, 1, 2))

    # Last 12 months (excluding the current month) and the last 3 months including it.
    v["last12_months"], v["last12_units"] = hm[-12:], hu[-12:]
    v["last12_bills"] = [h["bill_amount"] for h in prev_hist][-12:]
    v["last3_months"], v["last3_units"] = all_m[-3:], all_u[-3:]

    # Payments: which history months show a payment and which do not.
    pays = [(h["month"], h["payment"], h["bill_amount"]) for h in prev_hist][-12:]
    for p in ex.get("payment_history") or []:  # KE prints a separate payment table
        if p.get("month") and p.get("payment") is not None and not any(x[0] == p["month"] and x[1] is not None for x in pays):
            pays.append((p["month"], p["payment"], p.get("billed")))
    v["months_with_payment"] = sorted({m for m, pay, _ in pays if isinstance(pay, (int, float)) and pay > 0})
    # "No payment" only where the bill printed a bill amount for that month but the payment cell is blank/zero.
    v["months_without_payment"] = sorted({m for m, pay, billed in pays
                                          if billed is not None and not (isinstance(pay, (int, float)) and pay > 0)}
                                         - set(v["months_with_payment"]))
    v["months_payment_not_printed"] = sorted({m for m, pay, billed in pays if billed is None and pay is None}
                                             - set(v["months_with_payment"]))
    v["payment_columns_printed"] = any(isinstance(pay, (int, float)) for _, pay, _ in pays)
    return v


STANDARD_CALCS = [
    ("tax_share_of_bill_pct", "pct(total_taxes, current_bill)"),
    ("charges_share_of_bill_pct", "pct(total_charges, current_bill)"),
    ("cost_per_unit_incl_taxes", "safe_div(current_bill, units)"),
    ("cost_per_unit_excl_taxes", "safe_div(total_charges, units)"),
    ("energy_rate_per_unit", "safe_div(energy_charges, units)"),
    ("late_payment_extra", "late_payment_extra"),
    ("late_payment_extra_pct", "pct(late_payment_extra, payable_within)"),
    ("history_avg_units_excl_current", "mean(history_units)"),
    ("history_avg_units_incl_current", "mean(all_units)"),
    ("history_max_month_excl_current", "argmax_month(history_months, history_units)"),
    ("history_max_units_excl_current", "max(history_units)"),
    ("history_min_month_excl_current", "argmin_month(history_months, history_units)"),
    ("history_min_units_excl_current", "min(history_units)"),
    ("history_months_count", "len(history_units)"),
    ("change_vs_previous_month_units", "units - previous_month_units"),
    ("change_vs_previous_month_pct", "pct_change(units, previous_month_units)"),
    ("change_vs_same_month_last_year_pct", "pct_change(units, same_month_last_year_units)"),
    ("current_vs_history_avg_pct", "pct_change(units, mean(history_units))"),
    ("days_from_issue_to_due", "days_between(issue_date, due_date)"),
    ("meter_difference", "current_reading - previous_reading"),
    ("sum_of_charge_lines", "sum(charge_line_amounts)"),
    ("highest_month_last12", "argmax_month(last12_months, last12_units)"),
    ("highest_units_last12", "max(last12_units)"),
    ("highest_month_incl_current", "argmax_month(all_months, all_units)"),
    ("summer_total_units", "sum(summer_units)"),
    ("winter_total_units", "sum(winter_units)"),
    ("summer_avg_units", "mean(summer_units)"),
    ("winter_avg_units", "mean(winter_units)"),
    ("summer_minus_winter_total", "sum(summer_units) - sum(winter_units)"),
    ("summer_minus_winter_avg", "mean(summer_units) - mean(winter_units)"),
    ("change_vs_same_month_last_year_units", "units - same_month_last_year_units"),
    ("avg_units_last12", "mean(last12_units)"),
    ("current_minus_avg_last12", "units - mean(last12_units)"),
    ("forecast_same_month_last_year", "next_month_last_year_units"),
    ("forecast_linear_trend", "linear_forecast(all_units)"),
    ("forecast_avg_last12", "mean(last12_units)"),
    ("avg_monthly_bill_last12", "mean(last12_bills)"),
    ("total_billed_last12", "sum(last12_bills)"),
    ("avg_monthly_bill_incl_current", "mean(last12_bills + [current_bill])"),
    ("months_paid_count", "len(months_with_payment)"),
    ("months_payment_not_printed_count", "len(months_payment_not_printed)"),
    ("estimate_avg_monthly_cost_from_units", "mean(last12_units + [units]) * safe_div(current_bill, units)"),
    ("months_unpaid_count", "len(months_without_payment)"),
    ("estimate_bill_at_last_month_units", "previous_month_units * safe_div(current_bill, units)"),
    ("last_month_billed_amount", "last(history_bills)"),
    ("sum_of_tax_lines", "sum(tax_line_amounts)"),
]


def run_calcs(pairs: list[tuple[str, str]], variables: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name, expr in pairs:
        try:
            out[name] = tidy(evaluate(expr, variables))
        except Exception:  # noqa: BLE001 - a bad expression must never break a run
            out[name] = None
    return out


def fact_sheet(result: dict[str, Any]) -> str:
    """Compact JSON the answering model sees (labels kept, identifiers never present)."""
    l1, ex = result["level1"], result.get("extras") or {}
    sheet = {
        "bill": {k: v for k, v in l1.items() if k not in ("charges", "taxes")},
        "charge_lines": [{"label": c.get("label") or c["type"], "type": c["type"], "amount": c["amount"]}
                         for c in l1.get("charges") or []],
        "tax_lines": [{"label": t.get("label") or t["type"], "type": t["type"], "amount": t["amount"]}
                      for t in l1.get("taxes") or []],
        "charge_details_with_rates": ex.get("charge_details") or [],
        "usage_history_oldest_first": [
            {"month": month_label(h["month"]), "units": h["units"], "bill_amount": h["bill_amount"], "payment": h["payment"]}
            for h in ex.get("usage_history") or []
        ],
        "payment_history": ex.get("payment_history") or [],
        "late_payment_options": ex.get("late_payment_options") or [],
        "printed_split_pct": ex.get("printed_split"),
        "other_printed_amounts": ex.get("other_amounts") or [],
        "meter_rows": ex.get("meter_rows") or [],
        "tariff_category": ex.get("tariff_category"),
        "connected_load_kw": ex.get("connected_load_kw"),
        "mdi_kw": ex.get("mdi_kw"),
        "net_metering": ex.get("net_metering"),
        "notices_translated": ex.get("notices") or [],
        "net_metering_evidence": ex.get("net_metering_evidence"),
        "fpa_details": ex.get("fpa_details") or [],
        "bill_insights": [{"title": i["title"], "detail": i["detail"], "action": i.get("action", ""),
                           "is_estimate": i.get("estimate", False)} for i in result.get("insights") or []],
    }
    return json.dumps(sheet, ensure_ascii=False, default=str)


def variables_doc(variables: dict[str, Any]) -> str:
    lines = []
    for k, v in variables.items():
        shown = json.dumps(v, default=str)
        lines.append(f"- {k} = {shown if len(shown) < 140 else shown[:137] + '...'}")
    return "\n".join(lines)
