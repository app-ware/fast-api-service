"""The only application module that talks to a language model.

Uses plain httpx without redirects or SDK retries. Ordered fallback for both roles and an optional
single shared-pool retry are bounded by the caller's deadline. Provider errors are mapped
to fixed codes; provider response bodies are never logged or returned.
"""

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Protocol

import httpx

from app.admission import Admission
from app.config import DevelopmentRoute, RouteApproval, Settings
from app.errors import AIError, model_not_configured


@dataclass(frozen=True)
class Completion:
    text: str
    finish_reason: str | None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost: Decimal | None = None
    model: str | None = None


logger = logging.getLogger("icare_ai.provider")


class ProviderFailure(AIError):
    """Internal classification. Only the original safe code and message cross the API."""

    def __init__(
        self, error: AIError, category: str, *, retryable: bool = False, shared_pool_wait: int = 0
    ) -> None:
        super().__init__(error.status, error.code, error.message)
        self.category = category
        self.retryable = retryable
        self.shared_pool_wait = shared_pool_wait


def _busy() -> AIError:
    return AIError(503, "model_busy", "Writing is temporarily unavailable.")


def _quota() -> AIError:
    return AIError(429, "account_quota", "The writing quota has been reached. Try again later.")


def _timeout() -> ProviderFailure:
    return ProviderFailure(
        AIError(504, "model_timeout", "The writing model took too long to answer."),
        "model_timeout",
        retryable=True,
    )


def _metadata(response: httpx.Response) -> dict[str, Any]:
    # Never infer scope from arbitrary provider prose. Key/account caps take precedence.
    try:
        metadata = response.json()["error"]["metadata"]
    except (ValueError, KeyError, TypeError):
        metadata = {}
    return metadata if isinstance(metadata, dict) else {}


def _limit_scope(response: httpx.Response) -> str:
    metadata = _metadata(response)
    scope = metadata.get("scope")
    source = metadata.get("limit_source")
    if (
        scope in ("account", "key", "organization", "user")
        or response.headers.get("X-RateLimit-Remaining") == "0"
    ):
        return "account_quota"
    # OpenRouter also sets limit_source on a saturated upstream free pool.
    if source == "upstream_provider_shared_pool":
        return "model_rate_limit"
    if source:
        return "account_quota"
    if scope in ("model", "provider", "endpoint"):
        return "model_rate_limit"
    # OpenRouter names the upstream provider only when relaying that provider's own limit.
    if metadata.get("provider_name"):
        return "model_rate_limit"
    return "unknown_rate_limit"


def attempt_budget(settings: Settings, remaining: float, count: int) -> float:
    reserve = min(settings.provider_fallback_reserve_seconds, remaining / count)
    return min(settings.provider_timeout_seconds, remaining - reserve * (count - 1))


class ChatProvider(Protocol):
    def require_classifier(self) -> None: ...

    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int,
        deadline: float | None = None,
        request_id: str | None = None,
        classifier: bool = False,
        check: Callable[[Completion], None] | None = None,
    ) -> Completion: ...


class OpenAICompatibleProvider:
    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None) -> None:
        self._settings = settings
        self.routes = [Admission(settings, model) for model in settings.models]
        self.admission = self.routes[0]
        self.classifiers: list[Admission] = []
        self._all_routes = self.routes.copy()
        for model in settings.classifier_models:
            judge = settings.route_for(model, classifier=True)
            if not judge:
                continue
            # A model approved for both roles must share its actual quota and circuit.
            reviewer = next((r for r in self.routes if r.policy == judge), None)
            if reviewer is None:
                reviewer = Admission(settings, model)
                reviewer.policy = judge
                self._all_routes.append(reviewer)
            self.classifiers.append(reviewer)
        self.classifier = self.classifiers[0] if self.classifiers else None
        self._account_until = 0.0
        self._quota_exhausted = False
        self._client = client or httpx.AsyncClient(follow_redirects=False, trust_env=False)

    def classifier_configured(self) -> bool:
        return any(route.eligible() for route in self.classifiers)

    def require_classifier(self) -> None:
        if not self.classifier_configured():
            raise model_not_configured()
        if time.monotonic() < self._account_until:
            raise _quota() if self._quota_exhausted else _busy()
        if not any(route.available() for route in self.classifiers):
            raise _busy()

    def configured(self) -> bool:
        # Transient capacity and cooldowns do not change configuration.
        return any(route.eligible() for route in self.routes)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int,
        deadline: float | None = None,
        request_id: str | None = None,
        classifier: bool = False,
        check: Callable[[Completion], None] | None = None,
    ) -> Completion:
        """Return the first answer that passes ``check``, trying eligible routes in order."""
        settings = self._settings
        loop = asyncio.get_running_loop()
        if deadline is None:
            deadline = loop.time() + settings.request_deadline_seconds
        last: AIError | None = None
        attempts = 0
        reason: str | None = None
        routes = self.routes
        if classifier:
            self.require_classifier()
            routes = self.classifiers
        # Give every eligible fallback priority. Only a rejection before inference
        # from a free shared pool with explicit Retry-After may repeat a route.
        pool_retry: Admission | None = None
        for index in range(len(routes) + 1):
            if index < len(routes):
                route = routes[index]
            else:
                if pool_retry is None:
                    break
                route = pool_retry
                wait = max(0.0, route.until - time.monotonic())
                if wait + settings.provider_fallback_reserve_seconds >= deadline - loop.time():
                    break
                if wait:
                    await asyncio.sleep(wait)
                reason = "shared_pool_retry"
            if time.monotonic() < self._account_until:
                raise _quota() if self._quota_exhausted else _busy()
            if not route.available():
                reason = reason or ("route_busy" if route.eligible() else "route_ineligible")
                continue
            remaining = deadline - loop.time()
            if remaining <= 0:
                raise AIError(504, "deadline_exceeded", "The suggestion took too long. Please try again.")
            count = 1 + sum(r.available() for r in routes[index + 1 :])
            budget = attempt_budget(settings, remaining, count)
            started = loop.time()
            attempts += 1
            error = None
            try:
                with route.reserve():
                    try:
                        async with asyncio.timeout_at(min(deadline, started + budget)):
                            result = await self._send(route, messages, max_tokens, budget, classifier)
                    except TimeoutError as exc:
                        raise _timeout() from exc
                # Outside the reservation: a rejected answer is not a provider outage.
                if check is not None:
                    try:
                        check(result)
                    except AIError as exc:
                        raise ProviderFailure(
                            exc, exc.code, retryable=settings.provider_fallback_on_rejected
                        ) from exc
                return result
            except AIError as exc:
                error = exc.category if isinstance(exc, ProviderFailure) else exc.code
                if not isinstance(exc, ProviderFailure) or not exc.retryable:
                    raise
                last = exc
                if (
                    pool_retry is None
                    and route.model.endswith(":free")
                    and 0 < exc.shared_pool_wait <= settings.provider_shared_pool_retry_max_wait_seconds
                ):
                    pool_retry = route
            except asyncio.CancelledError:
                error = "deadline_exceeded" if loop.time() >= deadline else "cancelled"
                raise
            finally:
                logger.info(
                    "provider_attempt",
                    extra={
                        "request_id": request_id,
                        "requested_model": routes[0].model,
                        "stage": "classification" if classifier else "generation",
                        "attempt_model": route.model,
                        "attempt_count": attempts,
                        "fallback_reason": reason,
                        "provider_error_class": error,
                        "attempt_latency_ms": round((loop.time() - started) * 1000),
                    },
                )
            reason = error
        if last is not None:
            raise last
        failure = _busy() if self.configured() else model_not_configured()
        logger.info(
            "provider_skipped",
            extra={
                "request_id": request_id,
                "requested_model": routes[0].model,
                "stage": "classification" if classifier else "generation",
                "attempt_count": 0,
                "provider_error_class": failure.code,
                "fallback_reason": reason,
            },
        )
        raise failure

    async def _send(
        self,
        route: Admission,
        messages: list[dict[str, str]],
        max_tokens: int,
        budget: float,
        classifier: bool = False,
    ) -> Completion:
        settings = self._settings
        api_key = settings.provider_api_key.get_secret_value() if settings.provider_api_key else ""
        if not api_key or not settings.provider_model:
            raise model_not_configured()

        body: dict[str, Any] = {
            "model": route.model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": 0 if classifier else settings.provider_temperature,
            "stream": False,
        }
        approval = route.policy
        if approval is None:
            raise model_not_configured()
        max_price = {"prompt": 0, "completion": 0, "request": 0}
        max_cost = Decimal(0)
        if isinstance(approval, RouteApproval) and approval.max_price:
            max_price = approval.max_price.model_dump()
            max_cost = Decimal(str(approval.max_cost_usd))
        # Only an explicit development route for fabricated data can relax retention.
        relaxed = isinstance(approval, DevelopmentRoute) and approval.privacy == "provider_default"
        body["provider"] = {
            **({"data_collection": "allow"} if relaxed else {"data_collection": "deny", "zdr": True}),
            "only": [approval.endpoint],
            "allow_fallbacks": False,
            "require_parameters": True,
            "max_price": max_price,
        }
        if approval.reasoning:
            body["reasoning"] = {"effort": approval.reasoning}
        url = settings.provider_base_url.rstrip("/") + "/chat/completions"
        try:
            response = await self._client.post(
                url,
                json=body,
                headers={"Authorization": f"Bearer {api_key}"},
                timeout=httpx.Timeout(budget),
                follow_redirects=False,
            )
        except httpx.TimeoutException as exc:
            raise _timeout() from exc
        except httpx.HTTPError as exc:
            raise ProviderFailure(
                AIError(502, "model_unreachable", "The writing model could not be reached."),
                "model_unreachable",
                retryable=isinstance(exc, (httpx.NetworkError, httpx.RemoteProtocolError)),
            ) from exc

        status = response.status_code
        metadata = _metadata(response) if status >= 400 else {}
        if status == 403 and metadata.get("error_type") in ("content_policy_violation", "refusal"):
            raise AIError(502, "unsupported_content", "The suggestion could not be verified.")
        if status == 403 and "limit_source" in metadata:
            status = 402
        if status in (402, 429, 503):
            raw = response.headers.get("Retry-After", "")
            delay = min(300, int(raw)) if raw.isascii() and raw.isdigit() and len(raw) < 9 else 0
            if delay:
                route.until = max(route.until, time.monotonic() + delay)
            if status != 503:
                category = "account_quota" if status == 402 else _limit_scope(response)
                if category != "model_rate_limit":
                    self._quota_exhausted = category == "account_quota"
                    self._account_until = max(self._account_until, time.monotonic() + max(30, delay))
                    if self._quota_exhausted:
                        raise ProviderFailure(_quota(), category)
                if category == "model_rate_limit":
                    raise ProviderFailure(
                        AIError(503, "provider_busy", "The writing provider is busy. Try again later."),
                        category,
                        retryable=True,
                        shared_pool_wait=delay
                        if metadata.get("limit_source") == "upstream_provider_shared_pool"
                        else 0,
                    )
                raise ProviderFailure(_busy(), category)
        if status in (401, 403):
            for other in self._all_routes:
                other.blocked = True
            category = "authentication" if status == 401 else "authorization"
            raise ProviderFailure(model_not_configured(), category)
        if status != 200:
            retry = status in (404, 408, 500, 502, 503, 504)
            # One model may refuse parameters or sizes that another accepts.
            refused = status in (400, 413, 422) and settings.provider_fallback_on_rejected
            raise ProviderFailure(
                AIError(502, "model_error", "The writing model returned an error."),
                "provider_unavailable" if retry else "request_rejected",
                retryable=retry or refused,
            )
        try:
            result = _parse_completion(response, route.model)
        except AIError as exc:
            if _reported_cost(response) == 0:
                raise ProviderFailure(
                    exc, exc.code, retryable=settings.provider_fallback_on_rejected
                ) from exc
            # Without a verified zero cost, a malformed success cannot prove the request was free.
            route.blocked = True
            raise
        if result.cost is None or result.cost > max_cost:
            logger.warning(
                "assist",
                extra={
                    "outcome": "cost_unverified",
                    "cost_usd": str(result.cost) if result.cost is not None else None,
                    "input_tokens": result.input_tokens,
                    "output_tokens": result.output_tokens,
                },
            )
            for other in self._all_routes:
                other.blocked = True
            raise AIError(503, "cost_unverified", "Provider cost could not be verified.")
        return result


def _cost(usage: dict[str, Any]) -> Decimal | None:
    amount = usage.get("cost")
    cost = Decimal(str(amount)) if type(amount) in (float, int) else None
    return cost if cost is not None and cost.is_finite() and cost >= 0 else None


def _reported_cost(response: httpx.Response) -> Decimal | None:
    try:
        usage = response.json()["usage"]
    except (ValueError, KeyError, TypeError):
        return None
    return _cost(usage) if isinstance(usage, dict) else None


def _parse_completion(response: httpx.Response, model: str) -> Completion:
    malformed = AIError(502, "model_malformed_output", "The writing model returned an unusable answer.")
    try:
        payload = response.json()
    except ValueError as exc:
        raise malformed from exc
    if not isinstance(payload, dict):
        raise malformed
    choices = payload.get("choices")
    if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
        raise malformed
    message = choices[0].get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, str):
        raise malformed
    finish_reason = choices[0].get("finish_reason")
    raw_usage = payload.get("usage")
    usage: dict[str, Any] = raw_usage if isinstance(raw_usage, dict) else {}
    return Completion(
        model=model,
        cost=_cost(usage),
        text=content,
        finish_reason=finish_reason if isinstance(finish_reason, str) else None,
        input_tokens=_int(usage.get("prompt_tokens")),
        output_tokens=_int(usage.get("completion_tokens")),
    )


def _int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None
