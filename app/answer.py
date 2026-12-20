"""Level 2 pipeline: plan calculations (LLM) -> execute them (Python) -> write answers (LLM)."""
from __future__ import annotations

import json
import logging
from typing import Any

from . import cache, llm, prompts
from .calc import CalcError, evaluate, tidy
from .config import settings
from .facts import STANDARD_CALCS, build_variables, fact_sheet, run_calcs, variables_doc
from .imaging import prepare_image
from .insights import build_insights
from .privacy import scrub

log = logging.getLogger("answer")

FALLBACK = ("I could not read enough of this bill to answer this reliably. "
            "Please check the printed bill for this detail.")


def _qblock(questions: list[tuple[str, str]]) -> str:
    return "\n".join(f"{qid}: {q}" for qid, q in questions)


def _base_key(result: dict[str, Any], questions: list[tuple[str, str]], tag: str) -> str:
    return cache.make_key(tag, settings.provider, settings.model, prompts.PROMPT_VERSION,
                          result["level1"], result.get("extras"), questions)


def plan_calculations(result: dict[str, Any], questions: list[tuple[str, str]],
                      variables: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    key = _base_key(result, questions, "plan")
    if (hit := cache.get("plan", key)) is not None:
        return hit
    try:
        raw = llm.generate_json(
            "plan", prompts.PLAN_SYSTEM,
            prompts.PLAN_PROMPT.format(facts=fact_sheet(result), variables=variables_doc(variables),
                                       questions=_qblock(questions)),
            max_tokens=3000,
        )
    except llm.LLMError as exc:
        log.warning("planning failed, using standard calculations only: %s", exc)
        return {}
    plan = {qid: [s for s in raw.get(qid, []) if isinstance(s, dict) and s.get("expr")] for qid, _ in questions}
    cache.put("plan", key, plan)
    return plan


def execute_plan(plan: dict[str, list[dict[str, Any]]], variables: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    done: dict[str, list[dict[str, Any]]] = {}
    for qid, steps in plan.items():
        rows = []
        for s in steps[:8]:
            try:
                value = tidy(evaluate(str(s["expr"]), variables))
                rows.append({"name": s.get("name"), "meaning": s.get("meaning"), "expr": s["expr"], "value": value})
            except (CalcError, TypeError, ValueError, ZeroDivisionError) as exc:
                rows.append({"name": s.get("name"), "expr": s["expr"], "value": None, "error": str(exc)[:80]})
        done[qid] = rows
    return done


def answer_questions(result: dict[str, Any], questions: list[tuple[str, str]],
                     image_bytes: bytes | None = None) -> dict[str, Any]:
    """Return {"answers": {qid: text}, "calculations": {...}, "standard": {...}}."""
    if "insights" not in result:
        result["insights"] = build_insights(result)
    variables = build_variables(result)
    standard = run_calcs(STANDARD_CALCS, variables)
    plan = plan_calculations(result, questions, variables)
    computed = execute_plan(plan, variables)

    key = _base_key(result, questions, "answer")
    answers: dict[str, str] = cache.get("answer", key) or {}

    missing = [(q, t) for q, t in questions if not str(answers.get(q, "")).strip()]
    image = prepare_image(image_bytes) if (image_bytes and settings.answer_with_image) else None
    for attempt in range(2):  # second pass only for any question the model skipped
        if not missing:
            break
        calcs = {"standard": standard, "per_question": {q: computed.get(q, []) for q, _ in missing}}
        try:
            raw = llm.generate_json(
                "answer", prompts.ANSWER_SYSTEM,
                prompts.ANSWER_PROMPT.format(facts=fact_sheet(result),
                                             calculations=json.dumps(calcs, ensure_ascii=False, default=str),
                                             questions=_qblock(missing)),
                image, max_tokens=6000,
            )
            for q, _ in missing:
                text = raw.get(q)
                if isinstance(text, str) and text.strip():
                    answers[q] = scrub(" ".join(text.split()))
        except llm.LLMError as exc:
            log.error("answering failed (attempt %d): %s", attempt + 1, exc)
        missing = [(q, t) for q, t in questions if not str(answers.get(q, "")).strip()]

    if not missing:
        cache.put("answer", key, answers)
    for q, _ in missing:
        answers[q] = FALLBACK
    return {"answers": answers, "calculations": computed, "standard": standard}


def summarise(result: dict[str, Any], language: str = "English") -> dict[str, Any]:
    """Plain-language summary for the UI (English or Urdu)."""
    key = cache.make_key("summary", settings.provider, settings.model, prompts.PROMPT_VERSION,
                         result["level1"], result.get("extras"), language)
    if (hit := cache.get("summary", key)) is not None:
        return hit
    variables = build_variables(result)
    facts = fact_sheet(result) + "\nComputed: " + json.dumps(run_calcs(STANDARD_CALCS, variables), default=str)
    raw = llm.generate_json("summary", prompts.SUMMARY_SYSTEM,
                            prompts.SUMMARY_PROMPT.format(language=language, facts=facts), max_tokens=2000)
    out = {"headline": scrub(str(raw.get("headline", ""))),
           "points": [scrub(str(p)) for p in raw.get("points", []) if str(p).strip()][:6]}
    cache.put("summary", key, out)
    return out
