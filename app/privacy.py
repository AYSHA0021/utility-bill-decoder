"""Last line of defence: remove anything that looks like a personal identifier
from free text before it is shown or written to a CSV."""
from __future__ import annotations

import re

_CNIC = re.compile(r"\b\d{5}-\d{7}-\d\b")
_LONG_ID = re.compile(r"(?<![\d,.])\d(?:[ \-]?\d){9,}(?!\d|[,.]\d)")  # 10+ digit reference/account numbers
_LABELLED = re.compile(
    r"(?i)\b(reference|ref\.?|consumer|account|contract|meter|invoice|cnic|customer)\s*(no\.?|number|id)\s*[:#]?\s*[A-Z0-9\- ]{4,}"
)


def _maybe_hide(m: re.Match[str]) -> str:
    """Hide only real ID-like numbers: 10+ digits with at least one group of 5+ digits.
    This keeps lists of units ("141 138 197 239") and dates ("2026-04-21 2026-04-24") intact."""
    groups = re.split(r"[ \-]", m.group())
    return "[hidden]" if max(len(g) for g in groups) >= 5 else m.group()


def scrub(text: str) -> str:
    if not text:
        return text
    text = _CNIC.sub("[hidden]", text)
    text = _LABELLED.sub(lambda m: f"{m.group(1)} {m.group(2)} [hidden]", text)
    text = _LONG_ID.sub(_maybe_hide, text)
    return text
