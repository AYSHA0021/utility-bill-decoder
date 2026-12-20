"""Level 1 schema plus deterministic normalisation of whatever the model returns.

The model reads the bill; this module makes the output follow the guide's rules
exactly: numbers not strings, CR -> negative, ISO dates, valid enum types,
zero lines skipped, every field present.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any

PROVIDERS = {"KE", "LESCO", "IESCO"}
CHARGE_TYPES = ["energy", "fixed", "fpa", "quarterly_adjustment", "surcharge", "meter_rent", "subsidy", "other"]
TAX_TYPES = ["gst", "electricity_duty", "income_tax", "municipal_tax", "other_tax"]

LEVEL1_FIELDS = [
    "provider", "tariff", "sanctioned_load_kw", "bill_month", "reading_date", "issue_date", "due_date",
    "previous_reading", "current_reading", "units_consumed", "charges", "total_charges", "taxes",
    "total_taxes", "current_bill", "arrears", "payable_within_due_date", "payable_after_due_date",
]
NUMERIC_FIELDS = [
    "sanctioned_load_kw", "previous_reading", "current_reading", "units_consumed", "total_charges",
    "total_taxes", "current_bill", "arrears", "payable_within_due_date", "payable_after_due_date",
]
DATE_FIELDS = ["reading_date", "issue_date", "due_date"]

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}


# --------------------------------------------------------------------------- #
# Scalars
# --------------------------------------------------------------------------- #
def to_number(value: Any) -> float | int | None:
    """'Rs. 19,964' -> 19964, '38209CR' -> -38209, '(12.5)' -> -12.5, '' -> None."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        num = float(value)
    else:
        text = str(value).strip()
        if not text or text.lower() in {"null", "none", "n/a", "na", "-", "--", "nil"}:
            return None
        credit = bool(re.search(r"\bcr\b|\dcr\b|cr$", text, flags=re.IGNORECASE))
        negative = text.startswith("(") and text.endswith(")")
        cleaned = re.sub(r"(?i)rs\.?|pkr|kwh|kw|units?", "", text).replace(",", "")
        match = re.search(r"-?\d+(?:\.\d+)?", cleaned)
        if not match:
            return None
        num = float(match.group())
        if (credit or negative) and num > 0:
            num = -num
    return int(num) if num.is_integer() else round(num, 4)


def _year(y: str) -> int:
    n = int(y)
    return 2000 + n if n < 100 else n


def to_date(value: Any) -> str | None:
    """Many printed styles -> 'YYYY-MM-DD'."""
    if not value:
        return None
    text = str(value).strip().lower()
    text = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", text)
    if m := re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", text):
        y, mo, d = int(m[1]), int(m[2]), int(m[3])
    elif m := re.fullmatch(r"(\d{1,2})[\s\-/.]+([a-z]{3,9})[\s\-/.,]+(\d{2,4})", text):
        d, mo, y = int(m[1]), MONTHS.get(m[2][:3]), _year(m[3])
    elif m := re.fullmatch(r"([a-z]{3,9})[\s\-/.]+(\d{1,2}),?[\s\-/.]+(\d{2,4})", text):
        mo, d, y = MONTHS.get(m[1][:3]), int(m[2]), _year(m[3])
    elif m := re.fullmatch(r"(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2,4})", text):
        d, mo, y = int(m[1]), int(m[2]), _year(m[3])
    else:
        return None
    try:
        return date(y, mo, d).isoformat() if mo else None
    except (TypeError, ValueError):
        return None


def to_month(value: Any) -> str | None:
    """'JUL 2026', 'Apr-26', 'SEP 26', '2026-07' -> 'YYYY-MM'."""
    if not value:
        return None
    text = str(value).strip().lower()
    if m := re.fullmatch(r"(\d{4})-(\d{1,2})(?:-\d{1,2})?", text):
        y, mo = int(m[1]), int(m[2])
    elif m := re.fullmatch(r"([a-z]{3,9})[\s\-/.,']*(\d{2,4})", text):
        mo, y = MONTHS.get(m[1][:3]), _year(m[2])
    elif m := re.fullmatch(r"(\d{1,2})[/\-](\d{2,4})", text):
        mo, y = int(m[1]), _year(m[2])
    else:
        return None
    if not mo or not 1 <= mo <= 12:
        return None
    return f"{y:04d}-{mo:02d}"


def to_provider(value: Any) -> str | None:
    if not value:
        return None
    text = str(value).upper()
    if "IESCO" in text or "ISLAMABAD" in text:
        return "IESCO"
    if "LESCO" in text or "LAHORE" in text:
        return "LESCO"
    if text in {"KE", "KESC"} or "K-ELECTRIC" in text or "KARACHI" in text or text.startswith("KE"):
        return "KE"
    return None


# --------------------------------------------------------------------------- #
# Line items
# --------------------------------------------------------------------------- #
_CHARGE_RULES = [
    (r"subsid|relief|govt\.? support|pm package", "subsidy"),
    (r"quarterly|\bqta\b|\buqa\b", "quarterly_adjustment"),
    (r"\bfca\b|\bfpa\b|fuel", "fpa"),
    (r"meter rent|service rent", "meter_rent"),
    (r"surcharge|\bphl\b", "surcharge"),
    (r"fixed", "fixed"),
    (r"variable|energy|cost of electricity|electricity charges", "energy"),
]
_TAX_RULES = [
    (r"sales tax|\bgst\b|\bst\b", "gst"),
    (r"electricity duty|\bed\b|e\.d", "electricity_duty"),
    (r"income tax|i\.tax", "income_tax"),
    (r"muct|kmc|municipal", "municipal_tax"),
    (r"tv|extra tax|further tax|ptv", "other_tax"),
]


def _infer_type(label: str, rules: list[tuple[str, str]]) -> str | None:
    low = label.lower()
    for pattern, kind in rules:
        if re.search(pattern, low):
            return kind
    return None


SUBTOTAL_LABELS = {"electricity charges", "taxes and duties", "taxes", "electricity charges for current month",
                   "taxes & duties", "government charges"}


def _drop_subtotals(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Remove a line whose amount equals the sum of the other lines (a subtotal row)."""
    if len(items) < 3:
        return items
    for i, item in enumerate(items):
        others = sum(x["amount"] for j, x in enumerate(items) if j != i)
        label = item.get("label", "").lower()
        looks_total = label in SUBTOTAL_LABELS or any(w in label for w in ("total", "net ", "subtotal"))
        if abs(others - item["amount"]) <= 1.0 and (looks_total or not label):
            return [x for j, x in enumerate(items) if j != i]
    return items


def normalise_items(raw: Any, allowed: list[str], rules: list[tuple[str, str]], fallback: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for entry in raw or []:
        if not isinstance(entry, dict):
            continue
        amount = to_number(entry.get("amount"))
        if amount is None or amount == 0:
            continue  # guide: skip blank lines and lines printed as 0
        label = str(entry.get("label") or "").strip()
        kind = str(entry.get("type") or "").strip().lower()
        inferred = _infer_type(label, rules) if label else None
        if inferred:
            kind = inferred
        if kind not in allowed:
            kind = fallback
        if kind == "subsidy" and amount > 0:
            amount = -amount  # guide: subsidies are deductions
        items.append({"type": kind, "amount": amount, "label": label})
    return _drop_subtotals(items)


# --------------------------------------------------------------------------- #
# Whole object
# --------------------------------------------------------------------------- #
def normalise_level1(raw: dict[str, Any], provider_hint: str | None = None) -> dict[str, Any]:
    """Return the full Level 1 object, with labelled line items kept for the UI."""
    out: dict[str, Any] = {}
    out["provider"] = to_provider(raw.get("provider")) or to_provider(provider_hint)
    tariff = raw.get("tariff")
    out["tariff"] = re.sub(r"\s+", "", str(tariff)) if tariff not in (None, "") else None
    for f in NUMERIC_FIELDS:
        out[f] = to_number(raw.get(f))
    for f in DATE_FIELDS:
        out[f] = to_date(raw.get(f))
    out["bill_month"] = to_month(raw.get("bill_month"))
    out["charges"] = normalise_items(raw.get("charges"), CHARGE_TYPES, _CHARGE_RULES, "other")
    out["taxes"] = normalise_items(raw.get("taxes"), TAX_TYPES, _TAX_RULES, "other_tax")

    return {k: out.get(k) for k in LEVEL1_FIELDS}


def to_submission(level1: dict[str, Any]) -> dict[str, Any]:
    """Strip the helper labels: exactly the fields the guide asks for, in order."""
    clean = {k: level1.get(k) for k in LEVEL1_FIELDS}
    clean["charges"] = [{"type": c["type"], "amount": c["amount"]} for c in level1.get("charges") or []]
    clean["taxes"] = [{"type": t["type"], "amount": t["amount"]} for t in level1.get("taxes") or []]
    return clean


def empty_level1(provider_hint: str | None = None) -> dict[str, Any]:
    """Valid all-null object, used only when extraction fails completely."""
    base = {k: None for k in LEVEL1_FIELDS}
    base["provider"] = to_provider(provider_hint)
    base["charges"], base["taxes"] = [], []
    return base
