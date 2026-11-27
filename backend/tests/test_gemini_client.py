"""
Gemini client behavior with scripted failures. The 429 payloads follow the shape
Google documents (QuotaFailure + RetryInfo); real responses were not available
when these were written, so the live smoke test is the real check.
"""
import asyncio

import pytest
from google.genai import errors

from app.services.llm import gemini_client as gc


def api_error(code, quota_id=None, retry_delay=None, message="boom", status="RESOURCE_EXHAUSTED"):
    details = []
    if quota_id:
        details.append({"@type": "type.googleapis.com/google.rpc.QuotaFailure",
                        "violations": [{"quotaId": quota_id, "quotaValue": "20"}]})
    if retry_delay:
        details.append({"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": retry_delay})
    return errors.APIError(code, {"error": {"code": code, "message": message, "status": status, "details": details}})


# ------------------------------------------------------- classification
def test_classify_daily_quota():
    e = api_error(429, "GenerateRequestsPerDayPerProjectPerModel-FreeTier", "70236s")
    assert gc.classify_rate_limit(e) == ("per_day", 70236.0)


def test_classify_per_minute_quota():
    e = api_error(429, "GenerateRequestsPerMinutePerProjectPerModel-FreeTier", "22s")
    assert gc.classify_rate_limit(e) == ("per_minute", 22.0)


def test_classify_unnamed_quota_uses_retry_hint():
    assert gc.classify_rate_limit(api_error(429, None, "30s"))[0] == "per_minute"
    assert gc.classify_rate_limit(api_error(429, None, "5000s"))[0] == "per_day"
    assert gc.classify_rate_limit(api_error(429))[0] == "per_minute"


def test_classify_reads_retry_hint_from_message_text():
    e = api_error(429, None, None, message="Quota exceeded. Please retry in 41.5s.")
    assert gc.classify_rate_limit(e) == ("per_minute", 41.5)


# ----------------------------------------------------------- throttling
def test_slots_are_spaced_out(monkeypatch):
    monkeypatch.setattr(gc, "_next_slot", 0.0)
    delays = [gc._reserve_delay(2.0) for _ in range(3)]
    assert delays[0] == pytest.approx(0, abs=0.05)
    assert delays[1] == pytest.approx(2.0, abs=0.1)
    assert delays[2] == pytest.approx(4.0, abs=0.1)


def test_defer_slots_pushes_next_call_back(monkeypatch):
    monkeypatch.setattr(gc, "_next_slot", 0.0)
    gc._defer_slots(30)
    assert gc._reserve_delay(1.0) == pytest.approx(30, abs=0.5)


# ----------------------------------------------- _call_model (fake client)
class FakeResponse:
    def __init__(self, text):
        self.text = text


def install_fake_client(monkeypatch, script):
    """script: list of exceptions or strings, consumed one per API call."""
    calls = []

    class _Models:
        async def generate_content(self, model, contents, config):
            calls.append(model)
            item = script.pop(0)
            if isinstance(item, Exception):
                raise item
            return FakeResponse(item)

    class _Aio:
        models = _Models()

        async def aclose(self):
            pass

    class FakeClient:
        def __init__(self, api_key=None):
            self.aio = _Aio()

    monkeypatch.setattr(gc.genai, "Client", FakeClient)
    monkeypatch.setattr(gc, "_next_slot", 0.0)
    monkeypatch.setattr(gc.settings, "gemini_min_interval_seconds", 0.0)
    monkeypatch.setattr(gc.settings, "gemini_api_key", "test-key")
    sleeps = []

    async def fake_sleep(seconds):
        sleeps.append(seconds)

    monkeypatch.setattr(gc.asyncio, "sleep", fake_sleep)
    return calls, sleeps


def test_per_minute_429_waits_then_succeeds(monkeypatch):
    calls, sleeps = install_fake_client(monkeypatch, [
        api_error(429, "GenerateRequestsPerMinutePerProjectPerModel-FreeTier", "12s"), '{"ok": true}'])
    assert asyncio.run(gc.generate_json("p")) == {"ok": True}
    assert len(calls) == 2 and any(s >= 12 for s in sleeps)


def test_daily_quota_falls_back_to_next_model(monkeypatch):
    monkeypatch.setattr(gc.settings, "gemini_model", "model-a")
    monkeypatch.setattr(gc.settings, "gemini_fallback_models", "model-b")
    calls, _ = install_fake_client(monkeypatch, [
        api_error(429, "GenerateRequestsPerDayPerProjectPerModel-FreeTier", "50000s"), '[1, 2]'])
    assert asyncio.run(gc.generate_json("p")) == [1, 2]
    assert calls == ["model-a", "model-b"]


def test_retired_model_404_falls_back(monkeypatch):
    monkeypatch.setattr(gc.settings, "gemini_model", "old-model")
    monkeypatch.setattr(gc.settings, "gemini_fallback_models", "new-model")
    calls, _ = install_fake_client(monkeypatch, [api_error(404, status="NOT_FOUND"), '{"a": 1}'])
    assert asyncio.run(gc.generate_json("p")) == {"a": 1}
    assert calls == ["old-model", "new-model"]


def test_all_models_out_of_quota_raises_clear_error(monkeypatch):
    monkeypatch.setattr(gc.settings, "gemini_model", "model-a")
    monkeypatch.setattr(gc.settings, "gemini_fallback_models", "model-b")
    daily = "GenerateRequestsPerDayPerProjectPerModel-FreeTier"
    install_fake_client(monkeypatch, [api_error(429, daily), api_error(429, daily)])
    with pytest.raises(gc.GeminiQuotaExhaustedError, match="model-a.*model-b.*midnight Pacific"):
        asyncio.run(gc.generate_json("p"))


def test_all_models_missing_raises_unavailable_not_quota(monkeypatch):
    monkeypatch.setattr(gc.settings, "gemini_model", "gone-1")
    monkeypatch.setattr(gc.settings, "gemini_fallback_models", "gone-2")
    install_fake_client(monkeypatch, [api_error(404, status="NOT_FOUND"), api_error(404, status="NOT_FOUND")])
    with pytest.raises(gc.GeminiUnavailableError, match="deprecations"):
        asyncio.run(gc.generate_json("p"))


def test_bad_api_key_is_reported_not_retried(monkeypatch):
    calls, _ = install_fake_client(monkeypatch, [
        api_error(400, message="API key not valid. Please pass a valid API key.", status="INVALID_ARGUMENT")])
    with pytest.raises(gc.GeminiUnavailableError, match="GEMINI_API_KEY"):
        asyncio.run(gc.generate_json("p"))
    assert len(calls) == 1


def test_server_error_is_retried_with_backoff(monkeypatch):
    calls, sleeps = install_fake_client(monkeypatch, [api_error(503, status="UNAVAILABLE"), '{"ok": 1}'])
    assert asyncio.run(gc.generate_json("p")) == {"ok": 1}
    assert len(calls) == 2 and sleeps


def test_missing_key_fails_fast(monkeypatch):
    monkeypatch.setattr(gc.settings, "gemini_api_key", None)
    with pytest.raises(gc.GeminiUnavailableError, match="GEMINI_API_KEY"):
        asyncio.run(gc.generate_json("p"))


def test_fenced_json_reply_is_accepted(monkeypatch):
    install_fake_client(monkeypatch, ['```json\n[{"a": 1}]\n```'])
    assert asyncio.run(gc.generate_json("p")) == [{"a": 1}]


def test_model_chain_is_deduplicated(monkeypatch):
    monkeypatch.setattr(gc.settings, "gemini_model", "a")
    monkeypatch.setattr(gc.settings, "gemini_fallback_models", "b, a ,,c")
    assert gc.settings.gemini_model_chain() == ["a", "b", "c"]
