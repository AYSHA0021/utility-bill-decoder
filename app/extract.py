"""Level 1 pipeline: image -> vision LLM -> normalise -> audit -> (optional) targeted re-read."""
from __future__ import annotations

import hashlib
import json
import logging
import time
from typing import Any

from . import cache, llm, prompts
from .config import settings
from .imaging import prepare_image
from .insights import build_insights
from .privacy import scrub
from .schema import empty_level1, normalise_level1, to_date, to_month, to_number, to_provider, to_submission
from .validate import failures, run_checks, score

log = logging.getLogger("extract")


def provider_from_name(name: str | None) -> str | None:
    """bill_id prefix -> provider hint (KESC_0002 -> KE)."""
    if not name:
        return None
    return to_provider(name.split("_")[0])


# --------------------------------------------------------------------------- #
# Extras clean-up
# --------------------------------------------------------------------------- #
def _num_list(rows: Any, num_keys: tuple[str, ...], month_key: str | None = None,
              date_keys: tuple[str, ...] = ()) -> list[dict[str, Any]]:
    out = []
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        item = dict(r)
        for k in num_keys:
            item[k] = to_number(r.get(k))
        for k in date_keys:
            item[k] = to_date(r.get(k))
        if month_key:
            item[month_key] = to_month(r.get(month_key))
        out.append(item)
    return out


def normalise_extras(raw: dict[str, Any] | None) -> dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    ex: dict[str, Any] = {
        "tariff_category": raw.get("tariff_category"),
        "connected_load_kw": to_number(raw.get("connected_load_kw")),
        "mdi_kw": to_number(raw.get("mdi_kw")),
        "multiplying_factor": to_number(raw.get("multiplying_factor")),
        "net_metering": bool(raw.get("net_metering")),
        "meter_rows": _num_list(raw.get("meter_rows"), ("previous", "current", "units")),
        "charge_details": _num_list(raw.get("charge_details"), ("units", "rate", "amount")),
        "payment_history": _num_list(raw.get("payment_history"), ("billed", "payment"), "month", ("paid_on",)),
        "late_payment_options": _num_list(raw.get("late_payment_options"), ("surcharge", "amount"), None, ("deadline",)),
        "other_amounts": [a for a in _num_list(raw.get("other_amounts"), ("amount",)) if a.get("amount") is not None],
        "notices": [scrub(str(n)) for n in (raw.get("notices") or []) if str(n).strip()][:8],
        "net_metering_evidence": scrub(str(raw.get("net_metering_evidence") or "")) or None,
        "fpa_details": [f for f in _num_list(raw.get("fpa_details"), ("amount", "rate", "units"))
                        if f.get("amount") is not None],
    }
    split = raw.get("printed_split") if isinstance(raw.get("printed_split"), dict) else {}
    ex["printed_split"] = {"energy_pct": to_number(split.get("energy_pct")), "tax_pct": to_number(split.get("tax_pct"))}

    # Usage history: valid months only, de-duplicated, oldest first.
    seen: dict[str, dict[str, Any]] = {}
    for row in _num_list(raw.get("usage_history"), ("units", "bill_amount", "payment"), "month"):
        if row.get("month") and (row.get("units") is not None or row.get("bill_amount") is not None):
            seen[row["month"]] = {k: row.get(k) for k in ("month", "units", "bill_amount", "payment")}
    ex["usage_history"] = [seen[m] for m in sorted(seen)]
    return ex


# --------------------------------------------------------------------------- #
# Model calls
# --------------------------------------------------------------------------- #
def _hint_text(hint: str | None) -> str:
    return f"Hint: the file name suggests the provider is {hint}. Confirm from the logo." if hint else ""


def _parse(raw: dict[str, Any], hint: str | None) -> tuple[dict[str, Any], dict[str, Any]]:
    level1_raw = raw.get("level1") if isinstance(raw.get("level1"), dict) else raw
    return normalise_level1(level1_raw, hint), normalise_extras(raw.get("extras"))


def _raw_view(level1: dict[str, Any], extras: dict[str, Any]) -> str:
    return json.dumps({"level1": level1, "extras": extras}, ensure_ascii=False)


def extract_bill(raw_bytes: bytes, name: str | None = None, use_cache: bool = True) -> dict[str, Any]:
    """Full Level 1 result for one image. Never raises for model errors: returns an
    all-null (but valid) object with an `error` message so batch runs never stop."""
    started = time.monotonic()
    hint = provider_from_name(name)
    image = prepare_image(raw_bytes)
    key = cache.make_key(hashlib.sha256(raw_bytes).hexdigest(), settings.provider, settings.model,
                         prompts.PROMPT_VERSION, settings.verify_pass, hint)

    if use_cache and (hit := cache.get("extract", key)):
        hit["from_cache"] = True
        hit["insights"] = build_insights(hit)  # always recomputed, so insight changes apply to cached bills
        return hit

    result: dict[str, Any] = {"name": name, "model": f"{settings.provider}/{settings.model}", "verified": False}
    try:
        raw = llm.generate_json(
            "extract", prompts.EXTRACT_SYSTEM,
            prompts.EXTRACT_PROMPT.format(provider_hint=_hint_text(hint)), image, max_tokens=6000,
        )
        level1, extras = _parse(raw, hint)
        checks = run_checks(level1, extras)

        problems = failures(checks)
        if problems and settings.verify_pass:
            issues = "\n".join(f"- {c['label']}: {c['detail']}" for c in problems)
            log.info("%s: audit found %d problem(s), re-reading", name, len(problems))
            try:
                raw2 = llm.generate_json(
                    "verify", prompts.EXTRACT_SYSTEM,
                    prompts.VERIFY_PROMPT.format(draft=_raw_view(level1, extras), issues=issues), image, max_tokens=6000,
                )
                level1_b, extras_b = _parse(raw2, hint)
                checks_b = run_checks(level1_b, extras_b)
                if len(failures(checks_b)) < len(problems):
                    level1, extras, checks = level1_b, extras_b, checks_b
                result["verified"] = True
            except llm.LLMError as exc:
                log.warning("%s: re-read failed, keeping first read (%s)", name, exc)

        result.update(level1=level1, extras=extras, checks=checks, score=score(checks), error=None)
    except llm.LLMError as exc:
        log.error("%s: extraction failed: %s", name, exc)
        level1 = empty_level1(hint)
        result.update(level1=level1, extras=normalise_extras(None), checks=[], score=0, error=str(exc))

    result["submission"] = to_submission(result["level1"])
    result["insights"] = build_insights(result)
    result["seconds"] = round(time.monotonic() - started, 1)
    if result["error"] is None:
        cache.put("extract", key, result)
    result["from_cache"] = False
    return result
