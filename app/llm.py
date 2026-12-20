"""One small interface over the three allowed providers.

Every call goes through `generate_json`, which adds:
  * a shared rate limiter (safe for the Gemini free tier, 15 requests/min)
  * retries with exponential back-off for rate limits and network errors
  * robust JSON parsing (strips ``` fences, finds the outermost object)
"""
from __future__ import annotations

import base64
import json
import logging
import random
import re
import threading
import time
from typing import Any

from .config import settings

log = logging.getLogger("llm")


class LLMError(RuntimeError):
    """The model call failed after all retries, or returned unusable output."""


# --------------------------------------------------------------------------- #
# Rate limiting
# --------------------------------------------------------------------------- #
class _RateLimiter:
    def __init__(self, per_minute: int) -> None:
        self.interval = 60.0 / max(per_minute, 1)
        self._next = 0.0
        self._lock = threading.Lock()

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            start = max(now, self._next)
            self._next = start + self.interval
        delay = start - time.monotonic()
        if delay > 0:
            time.sleep(delay)


_limiter = _RateLimiter(settings.requests_per_minute)
_clients: dict[str, Any] = {}
_client_lock = threading.Lock()


def _client() -> Any:
    with _client_lock:
        if settings.provider in _clients:
            return _clients[settings.provider]
        if settings.provider == "anthropic":
            import anthropic

            c = anthropic.Anthropic(api_key=settings.api_key, timeout=settings.request_timeout, max_retries=0)
        elif settings.provider == "openai":
            import openai

            c = openai.OpenAI(api_key=settings.api_key, timeout=settings.request_timeout, max_retries=0)
        elif settings.provider == "google":
            from google import genai

            c = genai.Client(api_key=settings.api_key)
        else:
            c = None
        _clients[settings.provider] = c
        return c


# --------------------------------------------------------------------------- #
# Provider calls (each returns raw text)
# --------------------------------------------------------------------------- #
_anthropic_temperature_ok = True  # flipped off once if the API refuses the parameter


def _call_anthropic(system: str, prompt: str, image: tuple[bytes, str] | None, max_tokens: int) -> str:
    global _anthropic_temperature_ok
    content: list[dict[str, Any]] = []
    if image:
        content.append({
            "type": "image",
            "source": {"type": "base64", "media_type": image[1], "data": base64.b64encode(image[0]).decode()},
        })
    content.append({"type": "text", "text": prompt})
    kwargs: dict[str, Any] = {
        "model": settings.model,
        "max_tokens": max_tokens,
        "system": system,
        "messages": [{"role": "user", "content": content}],
    }
    if _anthropic_temperature_ok:
        # Newer SDK versions dropped the keyword; the API still accepts it for Haiku 4.5.
        kwargs["extra_body"] = {"temperature": 0}
    try:
        resp = _client().messages.create(**kwargs)
    except Exception as exc:  # noqa: BLE001
        if _anthropic_temperature_ok and "temperature" in str(exc).lower():
            _anthropic_temperature_ok = False
            kwargs.pop("extra_body", None)
            resp = _client().messages.create(**kwargs)
        else:
            raise
    return "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")


def _call_openai(system: str, prompt: str, image: tuple[bytes, str] | None, max_tokens: int) -> str:
    content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
    if image:
        url = f"data:{image[1]};base64,{base64.b64encode(image[0]).decode()}"
        content.insert(0, {"type": "image_url", "image_url": {"url": url, "detail": "high"}})
    kwargs: dict[str, Any] = {
        "model": settings.model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}],
        "response_format": {"type": "json_object"},
    }
    if settings.model.startswith("gpt-5"):
        # gpt-5 family: reasoning tokens count toward the limit; temperature is fixed.
        kwargs["max_completion_tokens"] = max_tokens + 6000
        kwargs["reasoning_effort"] = "low"
    else:
        kwargs["max_tokens"] = max_tokens
        kwargs["temperature"] = 0
    resp = _client().chat.completions.create(**kwargs)
    return resp.choices[0].message.content or ""


def _call_google(system: str, prompt: str, image: tuple[bytes, str] | None, max_tokens: int) -> str:
    from google.genai import types

    parts: list[Any] = []
    if image:
        parts.append(types.Part.from_bytes(data=image[0], mime_type=image[1]))
    parts.append(prompt)
    resp = _client().models.generate_content(
        model=settings.model,
        contents=parts,
        config=types.GenerateContentConfig(
            system_instruction=system,
            temperature=0,
            max_output_tokens=max_tokens,
            response_mime_type="application/json",
        ),
    )
    return resp.text or ""


def _call_mock(task: str, prompt: str) -> str:
    from . import mock

    return json.dumps(mock.respond(task, prompt))


_PROVIDERS = {"anthropic": _call_anthropic, "openai": _call_openai, "google": _call_google}


# --------------------------------------------------------------------------- #
# JSON parsing
# --------------------------------------------------------------------------- #
def parse_json(text: str) -> dict[str, Any]:
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE).strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise LLMError("The model did not return JSON.") from None
        snippet = text[start : end + 1]
        snippet = re.sub(r",\s*([}\]])", r"\1", snippet)  # trailing commas
        try:
            data = json.loads(snippet)
        except json.JSONDecodeError as exc:
            raise LLMError(f"The model returned malformed JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise LLMError("The model returned JSON that is not an object.")
    return data


def _retryable(exc: Exception) -> bool:
    msg = f"{type(exc).__name__} {exc}".lower()
    keys = ("rate", "429", "quota", "overloaded", "529", "500", "502", "503", "504",
            "timeout", "timed out", "connection", "unavailable", "resource_exhausted", "malformed", "did not return")
    return any(k in msg for k in keys)


# --------------------------------------------------------------------------- #
# Public entry point
# --------------------------------------------------------------------------- #
def generate_json(
    task: str,
    system: str,
    prompt: str,
    image: tuple[bytes, str] | None = None,
    max_tokens: int = 4000,
) -> dict[str, Any]:
    """Call the configured model and return a parsed JSON object."""
    if settings.provider == "mock":
        return parse_json(_call_mock(task, prompt))

    call = _PROVIDERS[settings.provider]
    last: Exception | None = None
    for attempt in range(settings.max_retries + 1):
        _limiter.wait()
        try:
            started = time.monotonic()
            text = call(system, prompt, image, max_tokens)
            data = parse_json(text)
            log.info("%s ok in %.1fs (attempt %d)", task, time.monotonic() - started, attempt + 1)
            return data
        except Exception as exc:  # noqa: BLE001 - SDKs raise many types
            last = exc
            if attempt >= settings.max_retries or not _retryable(exc):
                break
            delay = min(60.0, (2 ** attempt) * 2) + random.uniform(0, 1.5)
            log.warning("%s failed (%s). Retrying in %.1fs", task, str(exc)[:160], delay)
            time.sleep(delay)
    raise LLMError(f"{task} failed: {last}")
