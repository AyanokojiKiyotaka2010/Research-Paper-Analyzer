"""
Gemini client (Stages 2.3, 3.1, 3.4). Free tier via Google AI Studio;
requires GEMINI_API_KEY in .env.

Free-tier quotas are small and Google no longer publishes them, so this client
is built around them rather than hoping they are generous:
  * calls are spaced out (GEMINI_MIN_INTERVAL_SECONDS) across all threads
  * a per-MINUTE 429 is retried after the delay the API asks for
  * a per-DAY 429 (or a model that no longer exists for this key) moves on to
    the next model in GEMINI_FALLBACK_MODELS, since quotas are counted per model
  * when every model is exhausted, a clear GeminiQuotaExhaustedError is raised
    instead of an opaque failure

Callers should still keep their call counts low (batch work into few prompts).
"""
import asyncio
import json
import logging
import re
import threading
import time

from google import genai
from google.genai import errors, types

from app.core.config import get_settings

settings = get_settings()
log = logging.getLogger(__name__)


class GeminiError(RuntimeError):
    """Base class for failures callers may want to report to the user."""


class GeminiQuotaExhaustedError(GeminiError):
    """Every configured model is out of (free-tier) quota."""


class GeminiUnavailableError(GeminiError):
    """Bad key, retired model names, or repeated server errors."""


class _DailyQuotaExceeded(Exception):
    pass


class _ModelUnavailable(Exception):
    pass


# ---------------------------------------------------------------- throttling
# Plain threading primitives on purpose: ingestion and novelty checks run in
# background threads that each create their own event loop, so asyncio locks
# created at import time would be bound to the wrong loop.
_throttle_lock = threading.Lock()
_next_slot = 0.0


def _reserve_delay(interval: float) -> float:
    """Reserves the next call slot and returns how long the caller must wait."""
    global _next_slot
    with _throttle_lock:
        now = time.monotonic()
        start = max(now, _next_slot)
        _next_slot = start + interval
        return start - now


def _defer_slots(seconds: float) -> None:
    """After a rate-limit response, push every thread's next call back."""
    global _next_slot
    with _throttle_lock:
        _next_slot = max(_next_slot, time.monotonic() + seconds)


# ------------------------------------------------------------ 429 handling
_RETRY_DELAY_RES = (
    re.compile(r"retryDelay\W+(\d+(?:\.\d+)?)s", re.I),
    re.compile(r"retry in (\d+(?:\.\d+)?)s", re.I),
)


def classify_rate_limit(exc: Exception) -> tuple[str, float | None]:
    """
    Returns ("per_day" | "per_minute", retry_after_seconds_or_None) for a 429.
    The API names the exhausted quota (e.g. ...PerDayPerProjectPerModel-FreeTier)
    in the error details; when it doesn't, a long retry hint implies a daily cap.
    """
    text = f"{exc} {getattr(exc, 'details', '')}"
    retry_after = None
    for pattern in _RETRY_DELAY_RES:
        match = pattern.search(text)
        if match:
            retry_after = float(match.group(1))
            break

    if re.search(r"PerDay", text, re.I) or re.search(r"quotaValue\W+0\b", text):
        return "per_day", retry_after  # a zero quota never recovers by waiting
    if re.search(r"PerMinute", text, re.I):
        return "per_minute", retry_after
    if retry_after is not None and retry_after > 120:
        return "per_day", retry_after
    return "per_minute", retry_after


# -------------------------------------------------------------------- calls
async def _call_model(model: str, prompt: str, temperature: float) -> str:
    attempts = settings.gemini_max_retries + 1
    for attempt in range(attempts):
        delay = _reserve_delay(settings.gemini_min_interval_seconds)
        if delay > 0:
            await asyncio.sleep(delay)

        # A fresh client per call: background tasks each run their own event
        # loop, and async HTTP connections must not be shared across loops.
        client = genai.Client(api_key=settings.gemini_api_key)
        try:
            response = await client.aio.models.generate_content(
                model=model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=temperature,
                    response_mime_type="application/json",
                ),
            )
            if not response.text:
                raise ValueError(f"Gemini returned an empty response (model {model}); it may have been blocked")
            return response.text

        except errors.APIError as exc:
            last_attempt = attempt == attempts - 1
            message = (exc.message or "").lower()

            if exc.code == 429:
                kind, retry_after = classify_rate_limit(exc)
                if kind == "per_day":
                    raise _DailyQuotaExceeded(model) from exc
                if last_attempt:
                    raise GeminiUnavailableError(f"Gemini kept rate-limiting {model} (per-minute limit)") from exc
                wait = min((retry_after or 20.0) + 1.0, 90.0)
                log.warning("Gemini per-minute limit on %s; waiting %.0fs", model, wait)
                _defer_slots(wait)
                continue

            if exc.code == 404:
                raise _ModelUnavailable(model) from exc
            if exc.code in (401, 403) or "api key" in message:
                raise GeminiUnavailableError(
                    "Gemini rejected the API key: check GEMINI_API_KEY in backend/.env and restart the backend"
                ) from exc
            if exc.code is not None and exc.code >= 500 and not last_attempt:
                await asyncio.sleep(2 ** (attempt + 1))
                continue
            raise GeminiUnavailableError(f"Gemini API error {exc.code}: {exc.message}") from exc

        finally:
            try:
                await client.aio.aclose()
            except Exception:  # noqa: BLE001 — cleanup must never mask the real error
                pass

    raise GeminiUnavailableError("Gemini call failed after retries")  # pragma: no cover


async def generate_json(prompt: str, *, temperature: float = 0.1) -> dict | list:
    """
    Sends a prompt that instructs the model to respond with ONLY JSON and
    parses the reply, trying each configured model in turn (see module docs).
    """
    if not settings.gemini_api_key:
        raise GeminiUnavailableError(
            "GEMINI_API_KEY is not set. This step needs a free Google AI Studio key: "
            "https://aistudio.google.com/app/apikey"
        )

    skipped_quota: list[str] = []
    skipped_missing: list[str] = []
    for model in settings.gemini_model_chain():
        try:
            text = await _call_model(model, prompt, temperature)
        except _DailyQuotaExceeded:
            log.warning("Gemini daily quota exhausted for %s; trying next model", model)
            skipped_quota.append(model)
            continue
        except _ModelUnavailable:
            log.warning("Gemini model %s is not available to this key; trying next model", model)
            skipped_missing.append(model)
            continue
        return parse_json_text(text)

    if skipped_quota:
        raise GeminiQuotaExhaustedError(
            "Gemini free-tier quota is used up for: " + ", ".join(skipped_quota)
            + (f" (not available to your key: {', '.join(skipped_missing)})" if skipped_missing else "")
            + ". Daily quotas reset at midnight Pacific time. Check https://aistudio.google.com/rate-limit "
            "and adjust GEMINI_MODEL / GEMINI_FALLBACK_MODELS in backend/.env."
        )
    raise GeminiUnavailableError(
        "None of the configured Gemini models are available to this API key: "
        + ", ".join(skipped_missing)
        + ". Model names get retired; see https://ai.google.dev/gemini-api/docs/deprecations "
        "and update GEMINI_MODEL / GEMINI_FALLBACK_MODELS in backend/.env."
    )


def parse_json_text(text: str) -> dict | list:
    """
    Parses a model response that should be pure JSON. Raises ValueError if it
    isn't valid JSON — callers should treat that as a retryable failure, not
    silently proceed with garbage data.
    """
    raw = text.strip()
    # Defensive: strip markdown code fences if the model adds them despite
    # response_mime_type — some Gemini versions have done this inconsistently.
    if raw.startswith("```"):
        raw = raw.strip("`")
        if raw.startswith("json"):
            raw = raw[4:]
        raw = raw.strip()

    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Gemini did not return valid JSON. Raw response: {raw[:500]}") from exc
