"""The OpenAI-compatible provider against a mocked transport: request shape and error mapping."""

import asyncio
import json
from collections.abc import Callable

import httpx
import pytest
from pydantic import SecretStr

from app.errors import AIError
from app.provider import OpenAICompatibleProvider
from tests.conftest import make_settings

MESSAGES = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]


def provider_for(
    handler: Callable[[httpx.Request], httpx.Response], **settings: object
) -> OpenAICompatibleProvider:
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    from tests.test_expansion import route

    return OpenAICompatibleProvider(make_settings(route_approval=route(), **settings), client)


def ok(content: object = "Answer.", finish: str = "stop") -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"content": content}, "finish_reason": finish}],
            "usage": {"cost": 0, "prompt_tokens": 12, "completion_tokens": 3},
        },
    )


def run(provider: OpenAICompatibleProvider) -> object:
    return asyncio.run(provider.complete(MESSAGES, max_tokens=250))


def test_request_shape_and_privacy_preferences() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return ok()

    completion = run(provider_for(handler))
    request = seen[0]
    assert str(request.url) == "https://openrouter.ai/api/v1/chat/completions"
    assert request.headers["Authorization"] == "Bearer provider-key"
    payload = json.loads(request.content)
    assert payload["model"] == "test/model:free"
    assert payload["max_tokens"] == 250
    assert payload["stream"] is False
    assert payload["messages"] == MESSAGES
    assert payload["provider"] == {
        "data_collection": "deny",
        "zdr": True,
        "only": ["test-endpoint"],
        "allow_fallbacks": False,
        "require_parameters": True,
        "max_price": {"prompt": 0, "completion": 0, "request": 0},
    }
    assert "reasoning" not in payload
    assert "models" not in payload
    assert completion.text == "Answer."  # type: ignore[attr-defined]
    assert completion.output_tokens == 3  # type: ignore[attr-defined]


def test_fallback_models_and_reasoning_are_configurable() -> None:
    seen: list[bytes] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.content)
        return ok()

    with pytest.raises(ValueError, match=":free"):
        run(provider_for(handler, provider_fallback_models=["vendor/fallback"]))
    assert not seen


def test_missing_provider_configuration_never_calls_out() -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return ok()

    for overrides in (
        {"provider_api_key": None},
        {"provider_api_key": SecretStr("")},
        {"provider_model": ""},
    ):
        with pytest.raises(AIError) as info:
            run(provider_for(handler, **overrides))
        assert info.value.code == "model_not_configured"
    assert calls == []


@pytest.mark.parametrize(
    ("response", "status", "code"),
    [
        (httpx.Response(429), 503, "model_busy"),
        (httpx.Response(401), 503, "model_not_configured"),
        (httpx.Response(403), 503, "model_not_configured"),
        (httpx.Response(500, text="provider stack trace"), 502, "model_error"),
        (httpx.Response(302, headers={"Location": "https://elsewhere.example"}), 502, "model_error"),
        (httpx.Response(200, text="not json"), 502, "model_malformed_output"),
        (httpx.Response(200, json={"choices": []}), 502, "model_malformed_output"),
        (
            httpx.Response(200, json={"choices": [{"message": {"content": None}}]}),
            502,
            "model_malformed_output",
        ),
        (httpx.Response(200, json=["x"]), 502, "model_malformed_output"),
    ],
)
def test_provider_responses_map_to_fixed_codes(response: httpx.Response, status: int, code: str) -> None:
    with pytest.raises(AIError) as info:
        run(provider_for(lambda _: response))
    assert (info.value.status, info.value.code) == (status, code)
    assert "stack trace" not in info.value.message


def test_redirects_are_never_followed() -> None:
    hops: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        hops.append(str(request.url))
        return httpx.Response(307, headers={"Location": "https://attacker.example/steal"})

    with pytest.raises(AIError):
        run(provider_for(handler))
    assert hops == ["https://openrouter.ai/api/v1/chat/completions"]


@pytest.mark.parametrize(
    ("exc", "code"),
    [
        (httpx.ReadTimeout("slow"), "model_timeout"),
        (httpx.ConnectTimeout("slow"), "model_timeout"),
        (httpx.ConnectError("down"), "model_unreachable"),
    ],
)
def test_transport_failures_map_to_fixed_codes(exc: Exception, code: str) -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        raise exc

    with pytest.raises(AIError) as info:
        run(provider_for(handler))
    assert info.value.code == code


def test_privacy_preferences_cannot_be_disabled() -> None:
    seen: list[bytes] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.content)
        return ok()

    with pytest.raises(AIError):
        run(provider_for(handler, provider_openrouter_privacy=False))
    assert not seen
