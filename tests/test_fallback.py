"""Synthetic transport only. Route evidence is fabricated for these tests."""

import asyncio
import json
import logging
from time import monotonic

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from pydantic_settings import SettingsError

from app.config import Settings
from app.errors import AIError
from app.fields_generated import DIGEST
from app.logging_config import JsonFormatter
from app.main import create_app
from app.provider import OpenAICompatibleProvider, attempt_budget
from tests.conftest import AUTH, body, make_settings
from tests.test_expansion import route
from tests.test_provider import ok, run

MODELS = [
    "google/gemma-4-31b-it:free",
    "google/gemma-4-26b-a4b-it:free",
    "nvidia/nemotron-3.5-lightning:free",
    "z-ai/glm-5.3:free",
]
APPROVALS = [
    route().model_copy(update={"model": model, "endpoint": f"pin/{i}"}) for i, model in enumerate(MODELS)
]
READINESS = "/internal/v1/text/readiness"
ASSIST = "/internal/v1/text/assist"


def settings(**options):
    return make_settings(
        **(
            {
                "provider_model": MODELS[0],
                "provider_fallback_models": MODELS[1:],
                "route_approvals": list(reversed(APPROVALS)),
            }
            | options
        )
    )


def mock_provider(handler, **options):
    return OpenAICompatibleProvider(
        settings(**options), httpx.AsyncClient(transport=httpx.MockTransport(handler))
    )


@pytest.mark.parametrize("position", range(4))
def test_order_and_pins(position):
    seen = []

    def handler(request):
        data = json.loads(request.content)
        index = len(seen)
        seen.append(data["model"])
        assert "models" not in data
        assert data["provider"] == {
            "allow_fallbacks": False,
            "zdr": True,
            "only": [f"pin/{index}"],
            "data_collection": "deny",
            "require_parameters": True,
            "max_price": {"prompt": 0, "completion": 0, "request": 0},
        }
        return ok() if index == position else httpx.Response(503)

    assert run(mock_provider(handler)).text == "Answer."
    assert seen == MODELS[: position + 1]


def test_all_fail_once_no_nested_retries():
    calls = []

    def handler(request):
        calls.append(json.loads(request.content)["model"])
        raise httpx.ConnectError("synthetic")

    with pytest.raises(AIError, match="model_unreachable"):
        run(mock_provider(handler))
    assert calls == MODELS


@pytest.mark.parametrize("status", [400, 401, 402, 403, 413, 422, 429, 307, 501])
def test_terminal_status(status):
    calls = []

    def handler(req):
        calls.append(req)
        return httpx.Response(status)

    provider = mock_provider(handler)
    with pytest.raises(AIError):
        run(provider)
    if status in (401, 402, 403, 429):
        with pytest.raises(AIError):
            run(provider)
    assert len(calls) == 1


@pytest.mark.parametrize("scope", ["account", "key", "unknown", None])
def test_non_model_rate_limits_stop_every_route(scope):
    calls = []

    def handler(req):
        calls.append(req)
        return httpx.Response(429, json={"error": {"metadata": {"scope": scope}}})

    provider = mock_provider(handler)
    for _ in range(2):
        with pytest.raises(AIError, match="account_quota" if scope in ("account", "key") else "model_busy"):
            run(provider)
    assert len(calls) == 1


def test_model_limit_cooldown_and_recovery(monkeypatch):
    now = [100.0]
    monkeypatch.setattr("app.admission.monotonic", lambda: now[0])
    calls = []

    def handler(req):
        calls.append(json.loads(req.content)["model"])
        if len(calls) == 1:
            return httpx.Response(429, json={"error": {"metadata": {"scope": "model"}}})
        return ok()

    provider = mock_provider(handler)
    run(provider)
    run(provider)
    now[0] += 301
    run(provider)
    assert calls == [MODELS[0], MODELS[1], MODELS[1], MODELS[0]]
    assert provider.admission.until == 0


def test_unapproved_expired_busy_and_unconfigured_skipped():
    calls = []

    def handler(req):
        calls.append(json.loads(req.content)["model"])
        return ok()

    provider = mock_provider(
        handler,
        route_approvals=[
            APPROVALS[1].model_copy(update={"expires_at": 1}),
            APPROVALS[2].model_copy(update={"rpm": 1}),
            APPROVALS[3],
            route(),
        ],
    )
    run(provider)
    run(provider)
    assert calls == MODELS[2:]


@pytest.mark.parametrize(
    "options",
    [
        {"provider_openrouter_privacy": False},
        {"route_approvals": []},
        {"provider_base_url": "https://example.invalid"},
        {"provider_api_key": None},
    ],
)
def test_fail_closed(options):
    provider = mock_provider(lambda req: pytest.fail("unexpected egress"), **options)
    with pytest.raises(AIError, match="model_not_configured"):
        run(provider)


def test_production_default_and_explicit_fallback():
    assert Settings(_env_file=None).provider_fallback_models == []
    calls = []

    def handler(req):
        calls.append(json.loads(req.content)["model"])
        return httpx.Response(502)

    with pytest.raises(AIError):
        run(mock_provider(handler, app_env="production", provider_fallback_models=[]))
    assert calls == MODELS[:1]
    with pytest.raises(AIError):
        run(mock_provider(handler, app_env="production", provider_fallback_models=[MODELS[3], MODELS[1]]))
    assert calls[1:] == [MODELS[0], MODELS[3], MODELS[1]]


@pytest.mark.parametrize(
    "options",
    [
        {"provider_model": "google/paid"},
        {"provider_model": ""},
        {"provider_fallback_models": [MODELS[0]]},
        {"provider_fallback_models": [MODELS[2]] * 2},
        {"provider_fallback_models": ["model:free"]},
        {"provider_fallback_models": ["a/b"]},
        {"provider_fallback_models": ["a/../b:free"]},
        {"provider_fallback_models": ["a/b:free "]},
        {"provider_fallback_models": [None]},
        {"provider_fallback_models": "[]"},
        {"route_approval": route()},
        {"route_approvals": [APPROVALS[0]] * 2},
        {"provider_fallback_reserve_seconds": 0},
        {"provider_timeout_seconds": -1},
        {"request_deadline_seconds": float("inf")},
        {"route_approvals": [route().model_dump() | {"strict_zdr": False}]},
        {"route_approvals": [route().model_dump() | {"endpoint": "*"}]},
    ],
)
def test_invalid_config(options):
    with pytest.raises(ValidationError):
        settings(**options)


def test_bad_env_json(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER_FALLBACK_MODELS", "[broken")
    with pytest.raises(SettingsError):
        Settings(_env_file=None)


@pytest.mark.parametrize(
    ("seconds", "count", "expected"), [(25, 4, 13), (25, 3, 17), (25, 2, 20), (25, 1, 20), (4, 4, 1)]
)
def test_reserve(seconds, count, expected):
    assert attempt_budget(settings(), seconds, count) == expected
    assert attempt_budget(settings(provider_fallback_reserve_seconds=2), 25, 4) == 19


def test_cancel_slow_attempt_then_succeed():
    cancelled = []
    calls = []

    async def handler(req):
        calls.append(req)
        if len(calls) == 1:
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.append(True)
        return ok()

    provider = mock_provider(handler, provider_timeout_seconds=0.06)
    assert run(provider).text == "Answer."
    assert len(calls) == 2 and cancelled == [True]
    assert all(r.active == 0 for r in provider.routes)


def test_outer_deadline_cancels_all_work():
    calls = []
    cancelled = []

    async def handler(req):
        calls.append(req)
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.append(True)

    provider = mock_provider(handler, request_deadline_seconds=0.24)
    with TestClient(create_app(provider._settings, provider)) as client:
        started = monotonic()
        resp = client.post(ASSIST, json=body(), headers=AUTH)
        assert monotonic() - started < 0.75
    assert resp.status_code == 504
    assert 1 <= len(calls) <= 4 and len(calls) == len(cancelled)
    assert all(r.active == 0 for r in provider.routes)


def test_expired_deadline():
    provider = mock_provider(lambda _: pytest.fail("late call"))
    with pytest.raises(AIError, match="deadline_exceeded"):
        asyncio.run(provider.complete([], max_tokens=10, deadline=0))


def test_cancel_does_not_fallback():
    calls = []

    async def handler(req):
        calls.append(req)
        raise asyncio.CancelledError

    provider = mock_provider(handler)
    with pytest.raises(asyncio.CancelledError):
        run(provider)
    assert len(calls) == 1 and provider.admission.active == 0


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, json={}),
        httpx.Response(200, json={"choices": [{"message": {"content": "X"}}], "usage": {"cost": 1}}),
    ],
)
def test_no_retry_on_unsafe_success(response):
    calls = []

    def handler(req):
        calls.append(req)
        return response

    with pytest.raises(AIError):
        run(mock_provider(handler))
    assert len(calls) == 1


def test_readiness_and_validation_do_not_spend_quota():
    calls = []

    def handler(req):
        calls.append(req)
        return ok("[CHILD] read 777 stories.")

    provider = mock_provider(handler, route_approvals=[APPROVALS[1]], app_env="development")
    with TestClient(create_app(provider._settings, provider), client=("127.0.0.1", 10001)) as client:
        assert client.get(READINESS).status_code == 401
        assert client.get(READINESS, headers=AUTH).json() == {
            "contract": DIGEST,
            "configured": True,
            "syntheticOnly": True,
            "classifierConfigured": False,
        }
        assert client.post(ASSIST, json=body(action="invalid"), headers=AUTH).status_code == 422
        assert not calls
        assert client.post(ASSIST, json=body(), headers=AUTH).status_code == 403
        assert not calls
        assert (
            client.post(ASSIST, json=body(), headers={**AUTH, "X-ICare-Synthetic": "development"}).status_code
            == 502
        )
        assert len(calls) == 1


def test_safe_correlated_logs(caplog):
    calls = []

    def handler(req):
        calls.append(req)
        return (
            httpx.Response(503, text="sensitive response") if len(calls) == 1 else ok("[CHILD] read a story.")
        )

    provider = mock_provider(handler)
    with (
        caplog.at_level(logging.INFO, logger="icare_ai"),
        TestClient(create_app(provider._settings, provider)) as client,
    ):
        res = client.post(ASSIST, json=body(), headers=AUTH)
    assert res.status_code == 200
    lines = [JsonFormatter().format(r) for r in caplog.records if r.name.startswith("icare_ai")]
    for value in ("provider-key", "sensitive response", "[CHILD]", "red a story", "read a story"):
        assert value not in str(lines)
    first, second, total = map(json.loads, lines)
    assert first["provider_error_class"] == second["fallback_reason"] == "provider_unavailable"
    assert first["request_id"] == second["request_id"] == total["request_id"] == res.json()["requestId"]
    assert second["attempt_count"] == 2 and second["attempt_latency_ms"] >= 0
    assert second["requested_model"] == MODELS[0] and total["successful_model"] == MODELS[1]
    assert total["latency_ms"] >= 0


@pytest.mark.parametrize("status", [404, 429])
def test_missing_endpoint_or_shared_pool_uses_next_pin(status):
    calls = []

    def handler(req):
        calls.append(json.loads(req.content)["model"])
        if len(calls) == 1:
            return httpx.Response(
                status,
                headers={"retry-after": "5"},
                json={"error": {"metadata": {"limit_source": "upstream_provider_shared_pool"}}},
            )
        return ok()

    provider = mock_provider(
        handler, provider_shared_pool_retry_max_wait_seconds=6, request_deadline_seconds=20
    )
    run(provider)
    assert calls == MODELS[:2]


def test_account_cap_beats_upstream_scope():
    calls = []

    def handler(req):
        calls.append(req)
        return httpx.Response(
            429,
            headers={"X-RateLimit-Remaining": "0"},
            json={"error": {"metadata": {"limit_source": "upstream_provider_shared_pool"}}},
        )

    provider = mock_provider(handler)
    for _ in range(2):
        with pytest.raises(AIError, match="account_quota"):
            run(provider)
    assert len(calls) == 1


def test_development_roles_are_separate_and_share_limits():
    policy = dict(
        model=MODELS[3], endpoint="selected/pin", roles=["generation"], rpm=3, daily=4, concurrent=1
    )
    config = dict(
        app_env="development", route_approvals=[], classifier_model=MODELS[3], development_routes=[policy]
    )
    provider = mock_provider(lambda _: ok(), **config)
    assert run(provider).model == MODELS[3]
    with pytest.raises(AIError, match="model_not_configured"):
        provider.require_classifier()
    policy["roles"].append("classification")
    provider = mock_provider(lambda _: ok(), **config)
    assert provider.classifier is provider.routes[3]
    assert not provider.routes[0].eligible()
    for env in ["production", "staging", "test"]:
        with pytest.raises(ValidationError):
            settings(**(config | {"app_env": env}))
    with pytest.raises(ValidationError):
        settings(**config, provider_cost_policy="paid_allowed")


def test_production_ignores_development_dotenv(tmp_path, monkeypatch):
    from app.config import get_settings

    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text(
        "AI_APP_ENV=development\nAI_PROVIDER_API_KEY=local-only\nAI_PROVIDER_ENABLED=true\n"
    )
    monkeypatch.setenv("AI_APP_ENV", "production")
    runtime = get_settings.__wrapped__()
    assert not runtime.provider_enabled and runtime.provider_api_key is None
    monkeypatch.setenv("AI_PROVIDER_ENABLED", "true")
    with pytest.raises(ValueError):
        get_settings.__wrapped__()


def test_paid_requires_production_pin_and_checks_reported_cost():
    prices = {"prompt": 1.0, "completion": 2.0, "request": 0.0}
    approval = route().model_dump() | dict(
        environment="production",
        model="vendor/paid",
        max_price=prices,
        max_cost_usd=0.02,
        free_open_source=False,
    )
    config = dict(
        app_env="production",
        provider_model="vendor/paid",
        provider_fallback_models=[],
        route_approvals=[approval],
    )
    with pytest.raises(ValidationError):
        settings(**config)
    config.update(provider_cost_policy="paid_allowed")
    costs = iter([0.01, 0.03])

    def handler(req):
        policy = json.loads(req.content)["provider"]
        assert policy["max_price"] == prices and policy["zdr"] and not policy["allow_fallbacks"]
        data = ok().json()
        data["usage"]["cost"] = next(costs)
        return httpx.Response(200, json=data)

    provider = mock_provider(handler, **config)
    assert run(provider).text == "Answer."
    with pytest.raises(AIError, match="cost_unverified"):
        run(provider)
    assert not provider.configured()


def pool_busy(delay="5", scope="provider"):
    return httpx.Response(
        429,
        headers={"Retry-After": delay},
        json={"error": {"metadata": {"scope": scope, "limit_source": "upstream_provider_shared_pool"}}},
    )


@pytest.mark.parametrize("classifier", [False, True])
@pytest.mark.parametrize("recover", [False, True])
def test_shared_pool_wait_once_within_deadline(monkeypatch, classifier, recover):
    now = [100.0]
    monkeypatch.setattr("app.admission.monotonic", lambda: now[0])
    # Patch the provider's clock without changing the event loop clock.
    from types import SimpleNamespace

    monkeypatch.setattr("app.provider.time", SimpleNamespace(monotonic=lambda: now[0]))
    waits = []

    async def wait(seconds):
        waits.append(seconds)
        now[0] += seconds

    monkeypatch.setattr("app.provider.asyncio.sleep", wait)
    calls = []

    def handler(req):
        calls.append(json.loads(req.content))
        if recover and len(calls) == 2:
            return ok()
        return pool_busy()

    provider = mock_provider(
        handler,
        route_approvals=[APPROVALS[-1]],
        classifier_model=MODELS[-1],
        classifier_approval=APPROVALS[-1],
        provider_shared_pool_retry_max_wait_seconds=6,
        request_deadline_seconds=15,
    )
    work = provider.complete([], max_tokens=32, classifier=classifier)
    if recover:
        assert asyncio.run(work).text == "Answer."
    else:
        with pytest.raises(AIError, match="provider_busy"):
            asyncio.run(work)
    assert waits == [5]
    assert len(calls) == 2 and calls[0] == calls[1]
    assert calls[0]["model"] == MODELS[-1]
    assert len(provider.classifier.calls) == 2


@pytest.mark.parametrize(
    ("delay", "scope", "deadline", "enabled"),
    [
        ("5", "provider", 8, 6),
        ("10", "provider", 20, 6),
        ("5", "account", 20, 6),
        ("", "provider", 20, 6),
        ("5", "provider", 20, 0),
    ],
)
def test_no_shared_pool_retry_outside_policy(delay, scope, deadline, enabled):
    calls = []

    def handler(req):
        calls.append(req)
        return pool_busy(delay, scope)

    provider = mock_provider(
        handler,
        route_approvals=[APPROVALS[0]],
        request_deadline_seconds=deadline,
        provider_shared_pool_retry_max_wait_seconds=enabled,
    )
    with pytest.raises(AIError, match="account_quota" if scope == "account" else "provider_busy"):
        run(provider)
    assert len(calls) == 1


def test_shared_pool_wait_is_cancellable():
    started = asyncio.Event()
    calls = []

    def handler(req):
        calls.append(req)
        started.set()
        return pool_busy()

    provider = mock_provider(
        handler,
        route_approvals=[APPROVALS[0]],
        request_deadline_seconds=20,
        provider_shared_pool_retry_max_wait_seconds=6,
    )

    async def cancel():
        task = asyncio.create_task(provider.complete([], max_tokens=32))
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(cancel())
    assert len(calls) == 1 and provider.admission.active == 0
