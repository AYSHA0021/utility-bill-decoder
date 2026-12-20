"""Offline mock model (MODEL_PROVIDER=mock). Used only for tests and UI work
without an API key. It returns the guide's worked example (KESC_0008)."""
from __future__ import annotations

import re
from typing import Any

GOLD_KESC_0008: dict[str, Any] = {
    "level1": {
        "provider": "KE", "tariff": "A1-R", "sanctioned_load_kw": 3, "bill_month": "2026-04",
        "reading_date": "2026-04-03", "issue_date": "2026-04-07", "due_date": "2026-04-21",
        "previous_reading": 8819, "current_reading": 8970, "units_consumed": 151,
        "charges": [
            {"label": "Fixed Charges", "type": "fixed", "amount": 900},
            {"label": "Variable Upto 100 Units (Protected)", "type": "energy", "amount": 1054},
            {"label": "Variable Upto 200 Units (Protected)", "type": "energy", "amount": 663.51},
            {"label": "Uniform Quarterly Adjustment", "type": "quarterly_adjustment", "amount": 52.91},
            {"label": "FCA Feb-26", "type": "fpa", "amount": 125.27},
            {"label": "Additional Surcharge (PHL)", "type": "surcharge", "amount": 64.93},
        ],
        "total_charges": 2860.62,
        "taxes": [
            {"label": "Electricity Duty", "type": "electricity_duty", "amount": 29.41},
            {"label": "Sales Tax u/s 3(1)", "type": "gst", "amount": 520.21},
            {"label": "MUCT (KMC)", "type": "municipal_tax", "amount": 20},
        ],
        "total_taxes": 569.62, "current_bill": 3430.24, "arrears": -0.53,
        "payable_within_due_date": 3430, "payable_after_due_date": 3716,
    },
    "extras": {
        "tariff_category": None, "connected_load_kw": 3, "mdi_kw": None, "multiplying_factor": None,
        "net_metering": False,
        "meter_rows": [{"label": "Energy", "previous": 8819, "current": 8970, "units": 151}],
        "charge_details": [
            {"label": "Fixed Charges", "units": 3, "rate": 300, "amount": 900},
            {"label": "Variable Upto 100 Units (Protected)", "units": 100, "rate": 10.54, "amount": 1054},
            {"label": "Variable Upto 200 Units (Protected)", "units": 51, "rate": 13.01, "amount": 663.51},
        ],
        "usage_history": [
            {"month": "2025-04", "units": 141}, {"month": "2025-05", "units": 138},
            {"month": "2025-06", "units": 197}, {"month": "2025-07", "units": 239},
            {"month": "2025-08", "units": 203}, {"month": "2025-09", "units": 179},
            {"month": "2025-10", "units": 173}, {"month": "2025-11", "units": 187},
            {"month": "2025-12", "units": 124}, {"month": "2026-01", "units": 96},
            {"month": "2026-02", "units": 98}, {"month": "2026-03", "units": 115},
            {"month": "2026-04", "units": 151},
        ],
        "payment_history": [
            {"month": "2026-03", "billed": 2577.31, "paid_on": "2026-03-16", "payment": 2577},
            {"month": "2026-02", "billed": 2782.51, "paid_on": "2026-02-19", "payment": 2783},
            {"month": "2026-01", "billed": 2780.55, "paid_on": "2026-01-15", "payment": 2780},
        ],
        "late_payment_options": [
            {"label": "22-Apr to 24-Apr (5% LPS)", "deadline": "2026-04-24", "surcharge": 143.03, "amount": 3574},
            {"label": "After 24-Apr (10% LPS)", "deadline": None, "surcharge": 286.06, "amount": 3716},
        ],
        "printed_split": {"energy_pct": 83.39, "tax_pct": 16.61},
        "other_amounts": [{"label": "Opening Balance", "amount": 2576.47}],
        "notices": ["FCA of XWDISCOs is also being charged to KE consumers as part of Uniform FCA from June 2025."],
    },
}


def respond(task: str, prompt: str) -> dict[str, Any]:
    if task in ("extract", "verify"):
        return GOLD_KESC_0008
    qids = re.findall(r"^(Q\d+|ASK\d*):", prompt, flags=re.MULTILINE)
    if task == "plan":
        return {q: [{"name": "tax_share", "expr": "pct(total_taxes, current_bill)", "meaning": "taxes as % of bill"},
                    {"name": "above_200", "expr": "count_above(history_units, 200)", "meaning": "months over 200"}]
                for q in qids}
    if task == "answer":
        return {q: f"(mock answer for {q}) Taxes are PKR 569.62 of PKR 3,430.24, about 16.6%." for q in qids}
    if task == "summary":
        return {"headline": "Pay PKR 3,430 by 21 April 2026.",
                "points": ["You used 151 units this month.", "Taxes are about 16.6% of the bill.",
                           "Paying after 24 April costs PKR 286 more."]}
    return {}
