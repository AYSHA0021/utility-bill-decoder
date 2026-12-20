"""Bill audit: arithmetic and sanity checks on the extracted values.

These checks never change values (the guide says extract as printed). They are
used two ways:
  1. to trigger one targeted re-read by the model when something looks misread;
  2. to show the person a "bill audit" panel in the UI.
"""
from __future__ import annotations

from typing import Any

TOL = 1.5  # bills round to the rupee in several places


def _close(a: float | None, b: float | None, tol: float = TOL) -> bool:
    return a is not None and b is not None and abs(a - b) <= tol


def run_checks(l1: dict[str, Any], extras: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Return a list of {id, label, status: pass|warn|fail|skip, detail}."""
    extras = extras or {}
    checks: list[dict[str, Any]] = []

    def add(cid: str, label: str, status: str, detail: str) -> None:
        checks.append({"id": cid, "label": label, "status": status, "detail": detail})

    # 1. Meter readings agree with units
    prev, cur, units = l1.get("previous_reading"), l1.get("current_reading"), l1.get("units_consumed")
    multi_meter = len(extras.get("meter_rows") or []) > 1 or extras.get("net_metering")
    if None in (prev, cur, units):
        add("units", "Readings match units", "skip", "Readings or units not available.")
    elif _close(cur - prev, units, 1):
        add("units", "Readings match units", "pass", f"{cur:g} - {prev:g} = {units:g} units.")
    else:
        status = "warn" if multi_meter else "fail"
        add("units", "Readings match units", status,
            f"{cur:g} - {prev:g} = {cur - prev:g}, but the bill shows {units:g} units"
            + (" (multi-register or net-metering bill, so a gap can be normal)." if multi_meter else "."))

    # 2. Charge lines add up to the charges subtotal
    charges, total_c = l1.get("charges") or [], l1.get("total_charges")
    fpa_outside = 0.0  # LESCO/IESCO print "Total FPA" outside the Net Electricity Charges subtotal
    if charges and total_c is not None:
        s = round(sum(c["amount"] for c in charges), 2)
        tol = max(TOL, len(charges) * 0.6)
        ok = _close(s, total_c, tol)
        note = ""
        if not ok:
            fpa = round(sum(c["amount"] for c in charges if c["type"] == "fpa"), 2)
            if fpa and _close(s - fpa, total_c, tol):
                ok, fpa_outside = True, fpa
                note = f" Total FPA of {fpa:,.2f} is billed on top of this subtotal, as LESCO/IESCO bills do."
        add("charges_sum", "Charge lines add up", "pass" if ok else "fail",
            f"Lines sum to {s:,.2f}; printed subtotal is {total_c:,.2f}.{note}")
    else:
        add("charges_sum", "Charge lines add up", "skip", "No itemised charges or no subtotal printed.")

    # 3. Tax lines add up to the tax subtotal
    taxes, total_t = l1.get("taxes") or [], l1.get("total_taxes")
    if taxes and total_t is not None:
        s = round(sum(t["amount"] for t in taxes), 2)
        ok = _close(s, total_t, max(TOL, len(taxes) * 0.6))
        add("taxes_sum", "Tax lines add up", "pass" if ok else "fail",
            f"Lines sum to {s:,.2f}; printed subtotal is {total_t:,.2f}.")
    else:
        add("taxes_sum", "Tax lines add up", "skip", "No itemised taxes or no subtotal printed.")

    # 4. Charges + taxes = current bill
    bill = l1.get("current_bill")
    if None not in (total_c, total_t, bill):
        ok = _close(total_c + total_t, bill, 2.5)
        add("bill_sum", "Charges + taxes = current bill", "pass" if ok else "warn",
            f"{total_c:,.2f} + {total_t:,.2f} = {total_c + total_t:,.2f}; bill shows {bill:,.2f}.")
    else:
        add("bill_sum", "Charges + taxes = current bill", "skip", "A subtotal is missing.")

    # 5. Current bill + arrears = amount payable
    arrears, within = l1.get("arrears"), l1.get("payable_within_due_date")
    if None not in (bill, within):
        expected = bill + (arrears or 0) + fpa_outside
        status = "pass" if _close(expected, within, 2.5) else "warn"
        fpa_txt = f" + FPA {fpa_outside:,.2f}" if fpa_outside else ""
        add("payable", "Bill + arrears = payable", status,
            f"{bill:,.2f} + arrears {arrears or 0:,.2f}{fpa_txt} = {expected:,.2f}; payable shows {within:,.2f}.")
    else:
        add("payable", "Bill + arrears = payable", "skip", "Current bill or payable amount missing.")

    # 6. Late amount is not lower than the on-time amount
    after = l1.get("payable_after_due_date")
    if None not in (within, after):
        ok = after >= within or within <= 0
        add("late", "Late amount ≥ on-time amount", "pass" if ok else "fail",
            f"On time {within:,.0f}; after due date {after:,.0f}.")
    else:
        add("late", "Late amount ≥ on-time amount", "skip", "One of the payable amounts is missing.")

    # 7. Dates in a sensible order
    rd, isd, dd = l1.get("reading_date"), l1.get("issue_date"), l1.get("due_date")
    present = [d for d in (rd, isd, dd) if d]
    if len(present) >= 2:
        ok = present == sorted(present)
        add("dates", "Reading ≤ issue ≤ due date", "pass" if ok else "fail", " → ".join(present))
    else:
        add("dates", "Reading ≤ issue ≤ due date", "skip", "Not enough dates printed.")

    # 8. Bill month close to the issue date
    bm = l1.get("bill_month")
    if bm and isd:
        y, m = map(int, bm.split("-"))
        iy, im = map(int, isd.split("-")[:2])
        gap = abs((iy * 12 + im) - (y * 12 + m))
        add("month", "Bill month matches issue date", "pass" if gap <= 1 else "fail",
            f"Bill month {bm}, issued {isd}.")
    else:
        add("month", "Bill month matches issue date", "skip", "Bill month or issue date missing.")

    # 9. Required fields present
    missing = [k for k in ("provider", "bill_month", "units_consumed", "current_bill", "payable_within_due_date")
               if l1.get(k) is None]
    add("required", "Key fields found", "pass" if not missing else "warn",
        "All key fields read." if not missing else "Not found: " + ", ".join(missing))

    return checks


def failures(checks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [c for c in checks if c["status"] == "fail"]


def score(checks: list[dict[str, Any]]) -> int:
    """0-100 confidence-style score shown in the UI."""
    counted = [c for c in checks if c["status"] != "skip"]
    if not counted:
        return 0
    pts = sum(1.0 if c["status"] == "pass" else 0.5 if c["status"] == "warn" else 0 for c in counted)
    return round(100 * pts / len(counted))
