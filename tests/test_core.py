"""Offline tests: no API key needed."""
import json

import pytest

from app.calc import CalcError, evaluate
from app.facts import STANDARD_CALCS, build_variables, run_calcs
from app.mock import GOLD_KESC_0008
from app.privacy import scrub
from app.schema import normalise_level1, to_date, to_month, to_number, to_submission
from app.extract import normalise_extras
from app.validate import failures, run_checks

# The guide's correct answer for KESC_0008 (section 5.7).
GUIDE_KESC_0008 = {
    "provider": "KE", "tariff": "A1-R", "sanctioned_load_kw": 3, "bill_month": "2026-04",
    "reading_date": "2026-04-03", "issue_date": "2026-04-07", "due_date": "2026-04-21",
    "previous_reading": 8819, "current_reading": 8970, "units_consumed": 151,
    "charges": [{"type": "fixed", "amount": 900}, {"type": "energy", "amount": 1054},
                {"type": "energy", "amount": 663.51}, {"type": "quarterly_adjustment", "amount": 52.91},
                {"type": "fpa", "amount": 125.27}, {"type": "surcharge", "amount": 64.93}],
    "total_charges": 2860.62,
    "taxes": [{"type": "electricity_duty", "amount": 29.41}, {"type": "gst", "amount": 520.21},
              {"type": "municipal_tax", "amount": 20}],
    "total_taxes": 569.62, "current_bill": 3430.24, "arrears": -0.53,
    "payable_within_due_date": 3430, "payable_after_due_date": 3716,
}


def _result():
    l1 = normalise_level1(GOLD_KESC_0008["level1"])
    return {"level1": l1, "extras": normalise_extras(GOLD_KESC_0008["extras"])}


def test_gold_matches_guide_exactly():
    assert to_submission(_result()["level1"]) == GUIDE_KESC_0008


def test_messy_model_output_is_normalised():
    raw = {
        "provider": "K-Electric", "tariff": "A1 - R", "sanctioned_load_kw": "3 kW", "bill_month": "Apr-26",
        "reading_date": "03-Apr-26", "issue_date": "07-Apr-2026", "due_date": "21st Apr 2026",
        "previous_reading": "8,819", "current_reading": "8970", "units_consumed": "151",
        "charges": [
            {"label": "Fixed Charges", "type": "fixed", "amount": "900.00"},
            {"label": "Variable Upto 100 Units", "type": "variable", "amount": "1,054.00"},
            {"label": "Meter rent", "type": "other", "amount": "0"},           # zero: skipped
            {"label": "Govt subsidy", "type": "other", "amount": "500"},       # becomes subsidy, negative
            {"label": "Electricity Charges", "type": "energy", "amount": 1454}, # subtotal: removed
        ],
        "taxes": [{"label": "GST", "type": "sales_tax", "amount": "38209CR"}],
        "arrears": "-0.53", "payable_within_due_date": "Rs. 3,430", "payable_after_due_date": None,
    }
    out = normalise_level1(raw)
    assert out["provider"] == "KE" and out["tariff"] == "A1-R" and out["sanctioned_load_kw"] == 3
    assert out["bill_month"] == "2026-04" and out["due_date"] == "2026-04-21"
    assert [c["type"] for c in out["charges"]] == ["fixed", "energy", "subsidy"]
    assert out["charges"][2]["amount"] == -500
    assert out["taxes"] == [{"type": "gst", "amount": -38209, "label": "GST"}]
    assert out["payable_within_due_date"] == 3430 and out["payable_after_due_date"] is None


@pytest.mark.parametrize("text,expected", [("17 JUL 26", "2026-07-17"), ("08 OCT 26", "2026-10-08"),
                                           ("25-Jun-26", "2026-06-25"), ("2026-04-03", "2026-04-03"),
                                           ("garbage", None)])
def test_dates(text, expected):
    assert to_date(text) == expected


def test_months_and_numbers():
    assert to_month("JUL 2026") == "2026-07" and to_month("SEP 26") == "2026-09"
    assert to_number("54770CR") == -54770 and to_number("39411 / 2") == 39411 and to_number("") is None


def test_audit_passes_on_gold_and_catches_misread():
    res = _result()
    assert not failures(run_checks(res["level1"], res["extras"]))
    bad = dict(res["level1"], total_charges=2680.62)  # transposed digits
    assert any(c["id"] == "charges_sum" for c in failures(run_checks(bad, res["extras"])))


def test_level2_numbers_match_guide_examples():
    v = build_variables(_result())
    std = run_calcs(STANDARD_CALCS, v)
    assert std["tax_share_of_bill_pct"] == 16.61                      # "about 16.6%"
    assert evaluate("count_above(history_units, 200)", v) == 2        # July and August 2025
    assert evaluate("months_above(history_months, history_units, 200)", v) == ["2025-07", "2025-08"]
    assert evaluate("count_above(all_units, 200)", v) == 2            # same with current month


def test_calculator_is_safe():
    with pytest.raises(CalcError):
        evaluate("__import__('os').system('echo hi')", {})
    with pytest.raises(CalcError):
        evaluate("units.__class__", {"units": 1})


def test_privacy_scrub():
    out = scrub("CNIC 35202-1234567-1, reference 12 11223 1234567, pay PKR 3,430 by 2026-04-21")
    assert "35202" not in out and "1234567" not in out and "PKR 3,430" in out


def test_csv_cell_is_one_line():
    cell = json.dumps(GUIDE_KESC_0008, separators=(",", ":"))
    assert "\n" not in cell and cell.startswith('{"provider":"KE"')


def test_privacy_keeps_normal_numbers():
    text = "Units were 141 138 197 239 between 2026-04-21 2026-04-24, total PKR 114,640.13"
    assert scrub(text) == text
