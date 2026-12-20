"""Route policy, cached outage behavior and neutral / external isolation."""

import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from app.errors import AIError
from app.main import create_app
from app.provider import OpenAICompatibleProvider
from tests.conftest import AUTH, body, make_settings
from tests.test_expansion import route


def test_cached_outage_and_half_open(monkeypatch: pytest.MonkeyPatch) -> None:
    now = [10.0]
    monkeypatch.setattr("app.admission.monotonic", lambda: now[0])
    calls = []

    def respond(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(503)

    settings = make_settings(route_approval=route())
    provider = OpenAICompatibleProvider(settings, httpx.AsyncClient(transport=httpx.MockTransport(respond)))
    with TestClient(create_app(settings, provider)) as client:
        path = "/internal/v1/text/assist"
        for _ in range(6):
            assert client.post(path, json=body(), headers=AUTH).status_code in (502, 503)
        assert len(calls) == 3
        for field in ("dailyReport.remarks", "dailyReport.notes"):
            assert (
                client.post(path, json=body(fieldId=field, action="draft", text=""), headers=AUTH).status_code
                == 200
            )
        assert len(calls) == 3
        now[0] += 301
        with provider.admission.reserve():
            with pytest.raises(AIError), provider.admission.reserve():
                pytest.fail("second probe")
        assert provider.admission.active == 0
        assert provider.admission.until == 0


@pytest.mark.parametrize("cost", [None, 0.5, "unknown"])
def test_unknown_or_nonzero_cost_stops_attempts(cost: object) -> None:
    calls = []

    def respond(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
                "usage": {"cost": cost},
            },
        )

    provider = OpenAICompatibleProvider(
        make_settings(route_approval=route()), httpx.AsyncClient(transport=httpx.MockTransport(respond))
    )
    for _ in range(2):
        with pytest.raises(AIError):
            asyncio.run(provider.complete([], max_tokens=1))
    assert len(calls) == 1


@pytest.mark.parametrize("field", ["provider_model", "provider_base_url"])
def test_route_approval_is_bound_to_destination(field: str) -> None:
    approval = route()
    settings = make_settings(route_approval=approval, **{field: "other/route:free"})
    provider = OpenAICompatibleProvider(settings)
    assert not provider.admission.eligible()
    asyncio.run(provider.aclose())


def test_retry_after_is_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("time.monotonic", lambda: 100.0)
    monkeypatch.setattr("app.admission.monotonic", lambda: 100.0)
    provider = OpenAICompatibleProvider(
        make_settings(route_approval=route()),
        httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _: httpx.Response(429, headers={"Retry-After": "9999999"}))
        ),
    )
    with pytest.raises(AIError):
        asyncio.run(provider.complete([], max_tokens=1))
    assert provider.admission.until == 400


def test_malformed_success_does_not_bypass_cost_gate() -> None:
    provider = OpenAICompatibleProvider(
        make_settings(route_approval=route()),
        httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _: httpx.Response(200, json={"usage": {"cost": 1}}))
        ),
    )
    with pytest.raises(AIError):
        asyncio.run(provider.complete([], max_tokens=1))
    assert not provider.admission.eligible()


def test_dotenv_approvals_survive_restart_without_renewal(monkeypatch, tmp_path):
    from app.config import get_settings
    from app.provider import OpenAICompatibleProvider
    from tests.test_expansion import route

    monkeypatch.chdir(tmp_path)
    policy = route()
    record = policy.model_dump_json()
    generation = (
        "AI_APP_ENV=development\n"
        "AI_PROVIDER_ENABLED=true\n"
        "AI_PROVIDER_API_KEY=test-only\n"
        f"AI_PROVIDER_MODEL={policy.model}\n"
        f"AI_CLASSIFIER_MODEL={policy.model}\n"
        f"AI_ROUTE_APPROVALS='[{record}]'\n"
    )
    env = tmp_path / ".env"
    env.write_text(generation + f"AI_CLASSIFIER_APPROVAL='{record}'\n", encoding="utf-8")
    clock = policy.expires_at - 86401
    monkeypatch.setattr("app.admission.time", lambda: clock)

    async def verify():
        nonlocal clock
        async with httpx.AsyncClient() as client:
            for _ in range(2):
                provider = OpenAICompatibleProvider(get_settings.__wrapped__(), client)
                assert provider.configured()
                assert provider.classifier is provider.admission
                provider.require_classifier()
                clock += 86400
            assert not provider.configured()
            with pytest.raises(AIError):
                provider.require_classifier()
            restarted = OpenAICompatibleProvider(get_settings.__wrapped__(), client)
            assert not restarted.configured()
            with pytest.raises(AIError):
                restarted.require_classifier()

            # Removing just the classifier approval must keep contextual Complete closed.
            clock = policy.expires_at - 1
            env.write_text(generation, encoding="utf-8")
            generation_only = OpenAICompatibleProvider(get_settings.__wrapped__(), client)
            assert generation_only.configured()
            with pytest.raises(AIError):
                generation_only.require_classifier()

    asyncio.run(verify())
