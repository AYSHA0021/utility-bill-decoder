"""Customer insights and recommendations, computed only from the bill's own numbers.

No LLM call: every insight is deterministic, instant, free and grounded in
printed values. Each insight has:
  id, level (alert | watch | good | info), title, detail, action, estimate (bool)
Estimates always say how they were calculated.
"""
from __future__ import annotations

import re
from typing import Any

from .facts import STANDARD_CALCS, build_variables, month_label, run_calcs

LEVEL_ORDER = {"alert": 0, "watch": 1, "good": 2, "info": 3}
MAX_INSIGHTS = 8


def _pkr(v: float | None) -> str:
    if v is None:
        return "not shown"
    sign = "-" if v < 0 else ""
    v = abs(v)
    return f"{sign}PKR {v:,.0f}" if float(v).is_integer() or v >= 1000 else f"{sign}PKR {v:,.2f}"


def _pct(v: float) -> str:
    return f"{abs(v):.1f}%"


def _add(out: list[dict[str, Any]], iid: str, level: str, title: str, detail: str,
         action: str = "", estimate: bool = False) -> None:
    out.append({"id": iid, "level": level, "title": title, "detail": detail, "action": action, "estimate": estimate})


def _shift(m: str, delta: int) -> str:
    y, mo = map(int, m.split("-"))
    idx = y * 12 + (mo - 1) + delta
    return f"{idx // 12:04d}-{idx % 12 + 1:02d}"


def _slab_limits(charges: list[dict[str, Any]]) -> list[int]:
    """Unit limits printed in charge labels, e.g. 'Variable Upto 200 Units' -> 200."""
    limits = set()
    for c in charges:
        for m in re.finditer(r"(?:upto|up to|up-to|<=?|till)\s*(\d{2,4})\s*units?", (c.get("label") or "").lower()):
            limits.add(int(m.group(1)))
    return sorted(limits)


def build_insights(result: dict[str, Any]) -> list[dict[str, Any]]:
    l1, ex = result.get("level1") or {}, result.get("extras") or {}
    if not l1 or result.get("error"):
        return []
    v = build_variables(result)
    s = run_calcs(STANDARD_CALCS, v)
    out: list[dict[str, Any]] = []

    units, bill = v["units"], v["current_bill"]
    pay, after, extra = v["payable_within"], v["payable_after"], v["late_payment_extra"]
    rate = s.get("energy_rate_per_unit")            # average energy cost per unit on this bill
    all_in = s.get("cost_per_unit_incl_taxes")      # everything / units
    charges = l1.get("charges") or []

    # 1. Pay on time ---------------------------------------------------------
    if pay is not None and pay <= 0:
        _add(out, "credit", "good", "Nothing to pay this month",
             f"Your account is in credit by {_pkr(abs(pay))}." if pay < 0 else "The amount payable is zero.",
             "No payment is needed. Keep this bill for your records.")
    elif extra and extra > 0:
        due = v["due_date"]
        _add(out, "late_fee", "watch", f"Pay by the due date to save {_pkr(extra)}",
             f"If you pay after {_date(due) or 'the due date'}, the bill rises from {_pkr(pay)} to {_pkr(after)}"
             f" ({_pct(s['late_payment_extra_pct'])} more)." if s.get("late_payment_extra_pct") is not None else
             f"Paying late raises the bill to {_pkr(after)}.",
             "Set a reminder a few days before the due date, or pay through your banking app.")

    # 2. Arrears / carried-forward balance -----------------------------------
    arrears = v["arrears"]
    if arrears is not None and abs(arrears) >= 1:
        if arrears > 0:
            share = f", {_pct(arrears / pay * 100)} of what you owe now" if pay and pay > 0 else ""
            _add(out, "arrears", "alert", f"{_pkr(arrears)} unpaid from earlier bills",
                 f"Previous dues of {_pkr(arrears)} are added to this month's bill{share}.",
                 "Clear the old balance together with this bill so it does not keep carrying forward.")
        else:
            _add(out, "arrears_credit", "good", f"{_pkr(abs(arrears))} credit carried forward",
                 f"Your previous balance is a credit of {_pkr(abs(arrears))}, which lowers what you pay.")

    # 3. Peak demand above sanctioned load ------------------------------------
    mdi, load = v.get("mdi_kw"), v.get("sanctioned_load_kw")
    if mdi and load and mdi > load:
        _add(out, "mdi", "alert", "Peak demand is above your sanctioned load",
             f"Your maximum demand (MDI) was {mdi:g} kW, but your sanctioned load is {load:g} kW.",
             "Avoid running heavy appliances (AC, iron, water pump, geyser) at the same time.")

    # 4. Usage compared with your own history ----------------------------------
    vs_avg, avg = s.get("current_vs_history_avg_pct"), s.get("history_avg_units_excl_current")
    vs_last = s.get("change_vs_previous_month_pct")
    vs_year = s.get("change_vs_same_month_last_year_pct")
    if units is not None and units > 0 and vs_avg is not None and avg:
        extras = []
        if vs_last is not None:
            extras.append(f"{'up' if vs_last >= 0 else 'down'} {_pct(vs_last)} on last month")
        if vs_year is not None:
            extras.append(f"{'up' if vs_year >= 0 else 'down'} {_pct(vs_year)} on the same month last year")
        context = f" ({', '.join(extras)})" if extras else ""
        saving = ""
        if rate:
            saving = f" Each 10 units saved is worth about {_pkr(round(10 * rate))} in energy charges (estimate at this bill's average rate of PKR {rate:.2f} per unit)."
        if vs_avg >= 20:
            _add(out, "usage_high", "watch", f"You used {_pct(vs_avg)} more than usual",
                 f"{units:g} units this month against your average of {avg:g} units{context}.",
                 "Check what changed: AC or heater hours, a water pump, or a new appliance." + saving, bool(saving))
        elif vs_avg <= -15:
            _add(out, "usage_low", "good", f"You used {_pct(vs_avg)} less than usual",
                 f"{units:g} units this month against your average of {avg:g} units{context}.",
                 "Whatever you changed is working. Keep it up." + saving, bool(saving))
        else:
            _add(out, "usage_normal", "info", "Your usage is close to normal",
                 f"{units:g} units this month against your average of {avg:g} units{context}.",
                 saving.strip(), bool(saving))

    # 5. Close to (or just over) a unit limit printed on the bill --------------
    limits = _slab_limits(charges)
    if units and limits:
        margin = lambda L: max(round(L * 0.15), 10)  # noqa: E731 - 15% of the limit, at least 10 units
        over = [L for L in limits if 0 < units - L <= margin(L)]
        near = [L for L in limits if 0 <= L - units <= margin(L)]
        if over:
            L = over[-1]
            _add(out, "slab_over", "watch", f"You went {units - L:g} units over the {L}-unit line",
                 f"Your bill prints a charge line up to {L} units, and you used {units:g}. "
                 f"The units above {L} are billed on a separate line.",
                 f"Cutting about {units - L:g} units next month would keep you within the first {L} units.")
        elif near:
            L = near[0]
            title = (f"You are exactly at the {L}-unit line" if L == units
                     else f"Only {L - units:g} units below the {L}-unit line")
            _add(out, "slab_near", "watch", title,
                 f"Your bill prints a charge line up to {L} units, and you used {units:g}.",
                 f"Keep next month under {L} units to stay within that line.")

    # 6. Seasonal look-ahead from last year's history (estimate) --------------
    bm, hist = v["bill_month"], {h["month"]: h["units"] for h in ex.get("usage_history") or [] if h.get("units") is not None}
    if bm and all_in and units:
        nxt = _shift(bm, -11)  # next month, one year ago
        if nxt in hist and hist[nxt] is not None and hist[nxt] > 0:
            n = hist[nxt]
            est = round(n * all_in)
            change = (n - units) / units * 100
            level = "watch" if change >= 15 else "good" if change <= -15 else "info"
            title = ("Next month may cost more" if level == "watch" else
                     "Next month may cost less" if level == "good" else "Next month looks similar")
            _add(out, "forecast", level, title,
                 f"Last year, {month_label(_shift(bm, 1)).split()[0]} used {n:g} units. At this bill's all-in cost of "
                 f"PKR {all_in:.2f} per unit, that would be about {_pkr(est)}.",
                 "Plan ahead for the season: shift heavy use away from the hottest or coldest hours."
                 if level == "watch" else "", True)

    # 7. Taxes ------------------------------------------------------------------
    tax_share, total_t = s.get("tax_share_of_bill_pct"), v["total_taxes"]
    if tax_share is not None and total_t:
        biggest = max(l1.get("taxes") or [], key=lambda t: t["amount"], default=None)
        detail = f"Taxes and duties are {_pkr(total_t)}, {_pct(tax_share)} of this month's bill."
        if biggest:
            detail += f" The largest is {biggest.get('label') or biggest['type']} at {_pkr(biggest['amount'])}."
        _add(out, "taxes", "info", f"{_pct(tax_share)} of your bill is taxes", detail,
             "Taxes rise and fall with your charges, so using fewer units lowers them too.")

    # 8. Fuel and quarterly adjustments ------------------------------------------
    adj = sum(x for x in (v["fpa"], v["quarterly_adjustment"]) if x)
    if bill and abs(adj) >= 0.05 * abs(bill):
        if adj > 0:
            _add(out, "adjustments", "info", f"Adjustments add {_pkr(round(adj, 2))}",
                 f"Fuel price (FPA/FCA) and quarterly adjustments add {_pkr(round(adj, 2))}, "
                 f"{_pct(adj / bill * 100)} of this bill. These are listed separately from your energy charges.")
        else:
            _add(out, "adjustments", "good", f"Adjustments lowered your bill by {_pkr(round(abs(adj), 2))}",
                 "The fuel price and quarterly adjustment lines on this bill are negative.")

    # 9. Fixed charges -------------------------------------------------------------
    fixed, total_c = v["fixed_charges"], v["total_charges"]
    if fixed and total_c and fixed / total_c >= 0.25:
        _add(out, "fixed", "info", f"{_pkr(fixed)} is fixed every month",
             f"Fixed charges are {_pct(fixed / total_c * 100)} of your electricity charges. "
             "They do not depend on how many units you use.")

    # 10. Subsidy / net metering credits -------------------------------------------
    subsidy = v["subsidy"]
    if subsidy:
        _add(out, "subsidy", "good", f"A subsidy saved you {_pkr(abs(subsidy))}",
             f"The bill shows a government subsidy of {_pkr(abs(subsidy))}, already deducted.")
    for a in ex.get("other_amounts") or []:
        label = (a.get("label") or "").lower()
        if "net meter" in label and a.get("amount"):
            _add(out, "net_metering", "good", f"Net metering benefit of {_pkr(abs(a['amount']))}",
                 f"Your bill shows '{a['label']}' of {_pkr(a['amount'])} from the electricity you exported.",
                 "Keep solar panels clean and unshaded to maintain the export benefit.")
            break

    out.sort(key=lambda i: LEVEL_ORDER[i["level"]])
    return out[:MAX_INSIGHTS]


def _date(iso: str | None) -> str | None:
    if not iso:
        return None
    y, m, d = iso.split("-")
    return f"{int(d)} {month_label(f'{y}-{m}')}"
