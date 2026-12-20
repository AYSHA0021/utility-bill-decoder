"""Insights must be grounded in the bill and handle unusual bill types."""
import copy

from app.extract import normalise_extras
from app.insights import build_insights
from app.mock import GOLD_KESC_0008
from app.schema import normalise_level1


def _result(l1_changes=None, extras_changes=None):
    raw = copy.deepcopy(GOLD_KESC_0008)
    raw["level1"].update(l1_changes or {})
    raw["extras"].update(extras_changes or {})
    return {"level1": normalise_level1(raw["level1"]), "extras": normalise_extras(raw["extras"])}


def _ids(res):
    return {i["id"]: i for i in build_insights(res)}


def test_sample_bill_insights():
    ins = _ids(_result())
    assert "PKR 286" in ins["late_fee"]["title"]
    assert "16.6%" in ins["taxes"]["title"]
    assert ins["forecast"]["estimate"] is True and "138 units" in ins["forecast"]["detail"]
    assert "arrears" not in ins  # -0.53 is too small to mention


def test_unpaid_arrears_is_an_alert_and_listed_first():
    out = build_insights(_result({"arrears": 5000, "payable_within_due_date": 8430, "payable_after_due_date": 8900}))
    assert out[0]["id"] == "arrears" and out[0]["level"] == "alert"


def test_credit_bill_has_no_late_fee_warning():
    ins = _ids(_result({"payable_within_due_date": "54770CR", "payable_after_due_date": None}))
    assert "credit" in ins and "late_fee" not in ins


def test_high_usage_and_slab_line():
    ins = _ids(_result({"units_consumed": 230, "current_reading": 9049}))
    assert ins["usage_high"]["level"] == "watch"
    assert "30 units over the 200-unit line" in ins["slab_over"]["title"]


def test_near_slab_line():
    ins = _ids(_result({"units_consumed": 190, "current_reading": 9009}))
    assert "10 units below the 200-unit line" in ins["slab_near"]["title"]


def test_subsidy_net_metering_and_peak_demand():
    l1 = {"charges": GOLD_KESC_0008["level1"]["charges"] + [{"label": "Subsidies", "type": "subsidy", "amount": 3332}]}
    ex = {"mdi_kw": 5, "other_amounts": [{"label": "Net Metering Benefit", "amount": -114640.13}]}
    ins = _ids(_result(l1, ex))
    assert "3,332" in ins["subsidy"]["title"]
    assert "114,640" in ins["net_metering"]["title"]
    assert ins["mdi"]["level"] == "alert"


def test_failed_extraction_gives_no_insights():
    assert build_insights({"level1": {}, "extras": {}, "error": "x"}) == []
