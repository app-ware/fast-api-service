"""The only module that talks to a language model.

Uses a plain OpenAI-compatible ``/chat/completions`` call over httpx: no SDK-level retries (a user
retry is an explicit new Generate), no redirects, and a bounded timeout. Provider errors are mapped
to fixed codes; provider response bodies are never logged or returned.
"""

import logging
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Protocol

import httpx

from app.admission import Admission
from app.config import Settings
from app.errors import AIError, model_not_configured


@dataclass(frozen=True)
class Completion:
    text: str
    finish_reason: str | None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost: Decimal | None = None


class ChatProvider(Protocol):
    async def complete(self, messages: list[dict[str, str]], *, max_tokens: int) -> Completion: ...


class OpenAICompatibleProvider:
    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None) -> None:
        self._settings = settings
        self.admission = Admission(settings)
        self._client = client or httpx.AsyncClient(follow_redirects=False)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def complete(self, messages: list[dict[str, str]], *, max_tokens: int) -> Completion:
        with self.admission.reserve():
            return await self._send(messages, max_tokens)

    async def _send(self, messages: list[dict[str, str]], max_tokens: int) -> Completion:
        settings = self._settings
        api_key = settings.provider_api_key.get_secret_value() if settings.provider_api_key else ""
        if not api_key or not settings.provider_model:
            raise model_not_configured()

        body: dict[str, Any] = {
            "model": settings.provider_model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": settings.provider_temperature,
            "stream": False,
        }
        approval = settings.route_approval
        if approval is None:
            raise model_not_configured()
        body["provider"] = {
            "data_collection": "deny",
            "zdr": True,
            "only": [approval.endpoint],
            "allow_fallbacks": False,
            "require_parameters": True,
            "max_price": {"prompt": 0, "completion": 0, "request": 0},
        }
        if approval.reasoning:
            body["reasoning"] = {"effort": approval.reasoning}
        url = settings.provider_base_url.rstrip("/") + "/chat/completions"
        try:
            response = await self._client.post(
                url,
                json=body,
                headers={"Authorization": f"Bearer {api_key}"},
                timeout=httpx.Timeout(settings.provider_timeout_seconds),
                follow_redirects=False,
            )
        except httpx.TimeoutException as exc:
            raise AIError(504, "model_timeout", "The writing model took too long to answer.") from exc
        except httpx.HTTPError as exc:
            raise AIError(502, "model_unreachable", "The writing model could not be reached.") from exc

        status = response.status_code
        if status == 429:
            from time import monotonic

            delay = response.headers.get("Retry-After", "")
            if delay.isascii() and delay.isdigit() and len(delay) < 9:
                self.admission.until = max(self.admission.until, monotonic() + min(300, int(delay)))
            raise AIError(503, "model_busy", "The writing model is busy. Please try again shortly.")
        if status in (401, 403):
            # A provider credential problem is a service outage, never the caller's fault.
            raise model_not_configured()
        if status != 200:
            raise AIError(502, "model_error", "The writing model returned an error.")
        try:
            result = _parse_completion(response)
        except AIError:
            # A malformed success cannot prove the request was free.
            self.admission.blocked = True
            raise
        if result.cost is None or result.cost != 0:
            logging.getLogger("icare_ai.provider").warning(
                "assist",
                extra={
                    "outcome": "cost_unverified",
                    "cost_usd": str(result.cost) if result.cost is not None else None,
                    "input_tokens": result.input_tokens,
                    "output_tokens": result.output_tokens,
                },
            )
            self.admission.blocked = True
            raise AIError(503, "cost_unverified", "Provider cost could not be verified.")
        return result


def _parse_completion(response: httpx.Response) -> Completion:
    malformed = AIError(502, "model_malformed_output", "The writing model returned an unusable answer.")
    try:
        payload = response.json()
    except ValueError as exc:
        raise malformed from exc
    if not isinstance(payload, dict):
        raise malformed
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise malformed
    message = choices[0].get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, str):
        raise malformed
    finish_reason = choices[0].get("finish_reason")
    raw_usage = payload.get("usage")
    usage: dict[str, Any] = raw_usage if isinstance(raw_usage, dict) else {}
    amount = usage.get("cost")
    cost = Decimal(str(amount)) if type(amount) in (float, int) else None
    return Completion(
        cost=cost if cost is not None and cost.is_finite() and cost >= 0 else None,
        text=content,
        finish_reason=finish_reason if isinstance(finish_reason, str) else None,
        input_tokens=_int(usage.get("prompt_tokens")),
        output_tokens=_int(usage.get("completion_tokens")),
    )


def _int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None
