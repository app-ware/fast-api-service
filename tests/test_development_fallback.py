"""Four development routes with mocked transport: relaxed privacy, ordered fallback for both roles."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import RouteApproval
from app.errors import AIError
from app.main import create_app
from app.provider import OpenAICompatibleProvider
from tests.conftest import AUTH, body
from tests.test_expansion import route
from tests.test_fallback import ASSIST, MODELS, READINESS, pool_busy, settings
from tests.test_provider import ok, run

HEADERS = {**AUTH, "X-ICare-Synthetic": "development"}
GOOD = "[CHILD] was happy this morning."
DRAFT = body(action="draft", text="", context={"actor": "student", "moodMorning": "happy"})
JUDGES = [MODELS[3], *MODELS[:3]]


def dev_route(model, **options):
    return (
        dict(
            model=model,
            endpoint=f"pin/{MODELS.index(model)}",
            roles=["generation", "classification"],
            privacy="provider_default",
            rpm=10,
            daily=50,
            concurrent=1,
        )
        | options
    )


def dev(**options):
    return settings(
        **(
            dict(
                app_env="development",
                route_approvals=[],
                classifier_model=JUDGES[0],
                classifier_fallback_models=JUDGES[1:],
                development_routes=[
                    *(dev_route(m) for m in MODELS[:3]),
                    dev_route(MODELS[3], privacy="strict", reasoning="low"),
                ],
                provider_reasoning_effort="low",
                provider_fallback_on_rejected=True,
            )
            | options
        )
    )


def provider_for(handler, **options):
    return OpenAICompatibleProvider(dev(**options), httpx.AsyncClient(transport=httpx.MockTransport(handler)))


def exchange(replies, payload=None, **options):
    """Post one Assist request. Each reply answers the next outbound model call."""
    calls = []
    pending = iter(replies)

    def handler(req):
        calls.append(json.loads(req.content))
        return next(pending)

    provider = provider_for(handler, **options)
    with TestClient(create_app(provider._settings, provider), client=("127.0.0.1", 10001)) as client:
        response = client.post(ASSIST, json=payload or body(), headers=HEADERS)
    return response, [c["model"] for c in calls], provider, calls


def empty(cost=0):
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"content": None}, "finish_reason": "length"}],
            "usage": {"cost": cost},
        },
    )


def test_each_route_uses_its_own_privacy_and_reasoning():
    _, models, _, calls = exchange([httpx.Response(503)] * 3 + [ok("[CHILD] read a story.")])
    assert models == MODELS
    fixed = dict(
        allow_fallbacks=False,
        require_parameters=True,
        max_price=dict(prompt=0, completion=0, request=0),
    )
    for i, call in enumerate(calls[:3]):
        assert call["provider"] == dict(data_collection="allow", only=[f"pin/{i}"], **fixed)
        assert "reasoning" not in call
    assert calls[3]["provider"] == dict(data_collection="deny", zdr=True, only=["pin/3"], **fixed)
    assert calls[3]["reasoning"] == {"effort": "low"}


@pytest.mark.parametrize("env", ["test", "staging", "production"])
def test_relaxed_routes_are_development_only(env):
    with pytest.raises(ValidationError):
        dev(app_env=env)
    with pytest.raises(ValidationError):
        RouteApproval(**route().model_dump(), privacy="provider_default")


def test_privacy_defaults_to_strict():
    policy = dev_route(MODELS[0])
    del policy["privacy"]
    assert dev(development_routes=[policy]).development_routes[0].privacy == "strict"


@pytest.mark.parametrize(
    "options",
    [
        {"development_routes": []},
        {"classifier_fallback_models": [JUDGES[0]]},
        {"classifier_fallback_models": [MODELS[0]] * 2},
        {"classifier_fallback_models": ["vendor/paid"]},
        {"classifier_model": ""},
        {"classifier_fallback_models": MODELS[:2]},  # Nemotron keeps an unlisted reviewer role.
    ],
)
def test_invalid_reviewer_order(options):
    with pytest.raises(ValidationError):
        dev(**options)


def test_provider_named_limit_moves_on_but_account_limit_stops():
    def named(**headers):
        return httpx.Response(
            429, headers=headers, json={"error": {"metadata": {"provider_name": "Google", "raw": "busy"}}}
        )

    response, models, _, _ = exchange([named(), ok("[CHILD] read a story.")])
    assert response.status_code == 200 and models == MODELS[:2]
    response, models, _, _ = exchange([named(**{"X-RateLimit-Remaining": "0"})])
    assert response.json()["error"]["code"] == "account_quota" and models == MODELS[:1]


@pytest.mark.parametrize(
    "bad",
    [
        empty(),
        ok("[CHILD] read a", finish="length"),
        ok("Mina read a story."),
        ok("[CHILD] read 7 stories."),
        ok("قرأ [CHILD] قصة."),
        httpx.Response(400),
        httpx.Response(422),
    ],
)
def test_unusable_answer_tries_next_model_without_disabling_the_first(bad):
    response, models, provider, _ = exchange([bad, ok("[CHILD] read a story.")])
    assert response.json()["text"] == "[CHILD] read a story."
    assert models == MODELS[:2]
    assert provider.routes[0].available()
    # The same answer ends the request when the option is off.
    response, models, _, _ = exchange([bad], provider_fallback_on_rejected=False)
    assert response.status_code == 502 and models == MODELS[:1]


def test_last_rejection_is_reported_when_every_model_fails():
    response, models, _, _ = exchange([ok("Mina read a story.")] * 4)
    assert response.json()["error"]["code"] == "unexpected_placeholder" and models == MODELS


@pytest.mark.parametrize("cost", [None, 1])
def test_unverified_cost_never_falls_back(cost):
    for reply in (
        empty(cost),
        httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "[CHILD] read."}, "finish_reason": "stop"}],
                "usage": {"cost": cost},
            },
        ),
    ):
        response, models, provider, _ = exchange([reply])
        assert response.status_code >= 500 and models == MODELS[:1]
        assert not provider.routes[0].eligible()


def test_ungrounded_draft_tries_next_writer():
    response, models, _, _ = exchange([ok("[CHILD] played outside."), ok(GOOD), ok("YES")], DRAFT)
    assert response.json()["text"] == GOOD
    assert models == [*MODELS[:2], JUDGES[0]]


@pytest.mark.parametrize("bad", [pool_busy("60"), httpx.Response(503), ok("YES, looks good"), empty()])
def test_reviewer_falls_back(bad):
    response, models, _, _ = exchange([ok(GOOD), bad, ok("YES")], DRAFT)
    assert response.status_code == 200
    assert models == [MODELS[0], *JUDGES[:2]]


def test_clear_no_is_final():
    response, models, _, _ = exchange([ok(GOOD), ok("NO")], DRAFT)
    assert response.json()["error"]["code"] == "classifier_rejected"
    assert models == [MODELS[0], JUDGES[0]]


def test_busy_first_reviewer_does_not_block_complete():
    calls = []

    def handler(req):
        calls.append(json.loads(req.content)["model"])
        return ok(GOOD) if len(calls) == 1 else ok("YES")

    provider = provider_for(handler)
    provider.classifiers[0].until = float("inf")
    with TestClient(create_app(provider._settings, provider), client=("127.0.0.1", 10001)) as client:
        assert client.get(READINESS, headers=AUTH).json()["classifierConfigured"]
        assert client.post(ASSIST, json=DRAFT, headers=HEADERS).status_code == 200
        assert calls == [MODELS[0], JUDGES[1]]
        provider.classifiers[0].blocked = True
        assert client.get(READINESS, headers=AUTH).json()["classifierConfigured"]
        for reviewer in provider.classifiers:
            reviewer.blocked = True
        assert not client.get(READINESS, headers=AUTH).json()["classifierConfigured"]
    assert provider.classifiers == [provider.routes[3], *provider.routes[:3]]


def test_later_failure_keeps_the_shared_pool_retry(monkeypatch):
    waits = []

    async def wait(seconds):
        waits.append(seconds)
        provider.routes[0].until = 0

    calls = []

    def handler(req):
        calls.append(json.loads(req.content)["model"])
        return pool_busy("2") if len(calls) == 1 else ok() if len(calls) == 5 else httpx.Response(503)

    provider = provider_for(
        handler, provider_shared_pool_retry_max_wait_seconds=6, request_deadline_seconds=20
    )
    monkeypatch.setattr("app.provider.asyncio.sleep", wait)
    assert run(provider).text == "Answer."
    assert calls == [*MODELS, MODELS[0]] and len(waits) == 1


def test_all_busy_reports_provider_busy():
    with pytest.raises(AIError, match="provider_busy"):
        run(provider_for(lambda _: pool_busy("60")))
