"""
Offline demo of the validation layer (no API key needed).

Feeds a deliberately messy, model-style extraction into main.validate()
and prints the clean, schema-checked result.

    python source/demo_validate.py
"""
import json
import logging

from main import validate

logging.basicConfig(level=logging.WARNING, format="  ⚠ %(message)s")

# Made-up messy input, written the way a vision model might return it
messy = {
    "provider": "K-Electric",
    "tariff": "A1-R",
    "sanctioned_load_kw": "3 kW",
    "bill_month": "2026-04",
    "reading_date": "2026-04-03",
    "issue_date": "2026-04-07",
    "due_date": "21/04/2026",
    "previous_reading": "5,819",
    "current_reading": "5,970",
    "units_consumed": "151",
    "charges": [
        {"type": "Energy ", "amount": "Rs. 1,054.00"},
        {"type": "fixed", "amount": "900"},
        {"type": "FCA", "amount": "125.27"},
        {"type": "subsidy", "amount": "Rs. 0"},
    ],
    "total_charges": "Rs. 2,860.62",
    "taxes": [{"type": "GST", "amount": "520.21"}],
    "total_taxes": "569.62",
    "current_bill": "3,430.24",
    "arrears": "0.53 CR",
    "payable_within_due_date": "PKR 3,430",
    "payable_after_due_date": "Rs. 3,716/-",
}

print("Raw model output (messy):")
print("  provider=%r  due_date=%r  arrears=%r  total_charges=%r"
      % (messy["provider"], messy["due_date"], messy["arrears"], messy["total_charges"]))
print("\nValidating ...")
clean = validate(messy, "KESC_0008")
print("\nClean, schema-checked output:")
for key, value in clean.items():
    print(f"  {key:<24} {json.dumps(value)}")
