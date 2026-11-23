"""
Gemini client (Stage 2.3/5). Used for structural decomposition — tagging
raw TEI sections by type and extracting formal claims. Free tier via
Google AI Studio; requires GEMINI_API_KEY in .env.

This module only talks to the API and parses its JSON response. The
prompt design (what we ask Gemini to do) lives in
app.services.structural_decomposition, which calls this client.
"""
import json

import google.generativeai as genai

from app.core.config import get_settings

settings = get_settings()

_configured = False


def _ensure_configured():
    global _configured
    if not settings.gemini_api_key:
        raise RuntimeError(
            "GEMINI_API_KEY is not set. Structural decomposition requires a "
            "free Google AI Studio API key — see README for how to get one."
        )
    if not _configured:
        genai.configure(api_key=settings.gemini_api_key)
        _configured = True


async def generate_json(prompt: str, *, temperature: float = 0.1) -> dict | list:
    """
    Sends a prompt that instructs the model to respond with ONLY JSON,
    and parses the response. Raises ValueError if the response isn't
    valid JSON — callers should treat that as a retryable failure, not
    silently proceed with garbage data.
    """
    _ensure_configured()

    model = genai.GenerativeModel(settings.gemini_model)
    response = await model.generate_content_async(
        prompt,
        generation_config=genai.GenerationConfig(
            temperature=temperature,
            response_mime_type="application/json",
        ),
    )

    return parse_json_text(response.text)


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
