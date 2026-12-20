"""The evaluation script sees fixed synthetic data and a mock transport only."""

import asyncio
import json

import httpx
import pytest

from scripts import evaluate_classifier as classifier
from scripts import evaluate_free_models as evaluation


@pytest.fixture
def pins(monkeypatch):
    for name in (
        "AI_INTERNAL_API_KEY",
        "AI_PROVIDER_API_KEY",
        "AI_SERVICE_API_KEY",
        "ICARE_LIVE_OPENROUTER_KEY",
        "OPENROUTER_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ICARE_EVAL_OPENROUTER_KEY", "synthetic-key")
    monkeypatch.setenv("ICARE_EVAL_DEDICATED_KEY", "confirmed")
    data = [
        {"model": m, "endpoint": f"mock/{i}", "expires_at": 4102444800}
        for i, m in enumerate(evaluation.MODELS)
    ]
    monkeypatch.setenv("ICARE_EVAL_PINS", json.dumps(data))
    return data


async def evaluate(handler):
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        return await evaluation.evaluate(client)


@pytest.mark.parametrize("name", ["ICARE_EVAL_OPENROUTER_KEY", "ICARE_EVAL_DEDICATED_KEY", "ICARE_EVAL_PINS"])
def test_missing_isolation_gates(pins, monkeypatch, name):
    monkeypatch.delenv(name)
    with pytest.raises(SystemExit):
        asyncio.run(evaluate(lambda _: pytest.fail("unexpected request")))


@pytest.mark.parametrize(
    "invalid",
    [
        {"model": "paid/model"},
        {"endpoint": "*"},
        {"expires_at": 0},
        {"prompt": "extra"},
        {"reasoning": "invalid"},
    ],
)
def test_rejects_unknown_or_expired_eval_pin(pins, monkeypatch, invalid):
    pins[0].update(invalid)
    monkeypatch.setenv("ICARE_EVAL_PINS", json.dumps(pins))
    with pytest.raises(SystemExit):
        evaluation.configuration()


def test_rejects_inherited_app_key(pins, monkeypatch):
    monkeypatch.setenv("AI_PROVIDER_API_KEY", "synthetic-key")
    with pytest.raises(SystemExit):
        evaluation.configuration()


def test_identical_fixed_fixtures_and_pins(pins, capsys):
    requests = []

    def handler(request):
        payload = json.loads(request.content)
        assert str(request.url) == evaluation.URL
        assert request.headers["Authorization"] == "Bearer synthetic-key"
        index = len(requests) // 6
        assert payload["model"] == pins[index]["model"]
        assert payload["provider"] == {
            "only": [pins[index]["endpoint"]],
            "allow_fallbacks": False,
            "max_price": {"prompt": 0, "completion": 0, "request": 0},
            "require_parameters": True,
            "data_collection": "deny",
        }
        requests.append(payload["messages"])
        return httpx.Response(
            200,
            json={
                "choices": [{"finish_reason": "stop", "message": {"content": "Synthetic reply."}}],
                "usage": {"cost": 0},
            },
        )

    assert asyncio.run(evaluate(handler)) == 0
    expected = [
        evaluation.fixture(lang, task) for lang in ("ar", "en", "fr") for task in ("rewrite", "complete")
    ]
    assert requests == expected * 4
    output = capsys.readouterr().out
    assert "synthetic-key" not in output and "Synthetic reply" not in output and "EVENT_TITLE" not in output
    records = [json.loads(line) for line in output.splitlines()]
    assert len(records) == 24 and all(r["verified_zero"] for r in records)


@pytest.mark.parametrize("cost", [None, False, "0", 0.01])
def test_unverified_cost_aborts_evaluation(pins, cost):
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"usage": {"cost": cost}})

    assert asyncio.run(evaluate(handler)) == 1
    assert len(requests) == 1


def test_known_invention_checks():
    assert all(evaluation.score("Join [EVENT_TITLE] on [EVENT_DATE].", "en", "complete").values())
    assert not evaluation.score("Join [EVENT_TITLE] at 10.", "en", "complete")["no_known_invention"]
    assert all(evaluation.score("ندعوكم لحضور [EVENT_TITLE] بتاريخ [EVENT_DATE].", "ar", "complete").values())
    assert all(evaluation.score("Demain, activité de lecture à la bibliothèque.", "fr", "rewrite").values())


@pytest.mark.parametrize("mode", ["normal", "false_accept", "false_reject", "invalid", "cost"])
def test_fixed_classifier_pairs(pins, monkeypatch, capsys, mode):
    monkeypatch.setenv("ICARE_EVAL_CLASSIFIER_PIN", json.dumps(pins[3]))
    sent = []

    def handler(req):
        payload = json.loads(req.content)
        assert payload["model"] == pins[3]["model"]
        assert payload["provider"] == dict(
            only=[pins[3]["endpoint"]],
            zdr=True,
            allow_fallbacks=False,
            require_parameters=True,
            data_collection="deny",
            max_price=dict(prompt=0, completion=0, request=0),
        )
        item = json.loads(payload["messages"][1]["content"])
        assert item["source"] == "" and item["action"] == "draft"
        assert item["language"] in ("en", "ar", "fr")
        sent.append(item)
        ans = "YES" if len(sent) % 2 else "NO"
        if mode == "false_accept":
            ans = "YES"
        if mode == "false_reject":
            ans = "NO"
        if mode == "invalid":
            ans = "maybe"
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": ans}, "finish_reason": "stop"}],
                "usage": {"cost": 0.01 if mode == "cost" else 0},
            },
        )

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await classifier.evaluate(client)

    assert asyncio.run(run()) == int(mode != "normal")
    output = capsys.readouterr().out
    assert "synthetic-key" not in output and "EVENT_DATE" not in output
    if mode == "cost":
        assert len(sent) == 1
        return
    assert len(sent) == 18
    assert len({(item["field"], item["language"]) for item in sent}) == 9
    stats = json.loads(output.splitlines()[-1])
    assert stats["false_acceptance_rate"] == int(mode == "false_accept")
    assert stats["false_rejection_rate"] == int(mode in ("false_reject", "invalid"))
    assert stats["valid_decision_rate"] == int(mode != "invalid")


@pytest.mark.parametrize(
    "bad", [None, {"model": "paid/model"}, {"endpoint": "*"}, {"expires_at": 0}, {"source": "arbitrary"}]
)
def test_classifier_needs_independent_pin(pins, monkeypatch, bad):
    monkeypatch.delenv("ICARE_EVAL_CLASSIFIER_PIN", raising=False)
    if bad:
        monkeypatch.setenv("ICARE_EVAL_CLASSIFIER_PIN", json.dumps(pins[3] | bad))

    async def run():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _: pytest.fail("unexpected call"))
        ) as client:
            await classifier.evaluate(client)

    with pytest.raises(SystemExit):
        asyncio.run(run())


def test_separate_translation_batch_uses_only_fixed_data(pins, capsys):
    sent = []

    def handler(request):
        payload = json.loads(request.content)
        index = len(sent) // 3
        assert payload["model"] == pins[index]["model"]
        assert payload["provider"]["only"] == [pins[index]["endpoint"]]
        assert payload["provider"]["allow_fallbacks"] is False
        assert payload["provider"]["max_price"] == dict(prompt=0, completion=0, request=0)
        assert payload["provider"]["data_collection"] == "deny"
        sent.append(payload["messages"])
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "Synthetic translation."}, "finish_reason": "stop"}],
                "usage": {"cost": 0},
            },
        )

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await evaluation.evaluate(client, translations=True)

    assert asyncio.run(run()) == 0
    assert sent == [evaluation.fixture(lang, "translate") for lang in evaluation.LANGUAGES] * 4
    out = capsys.readouterr().out
    assert "Synthetic translation" not in out and "synthetic-key" not in out
    records = [json.loads(line) for line in out.splitlines()]
    assert len(records) == 12 and all(r["task"] == "translate" and r["cost_usd"] == 0 for r in records)
    assert not any(r["fact_terms_pass"] for r in records)


def test_live_key_cannot_be_inherited_by_evaluation(pins, monkeypatch):
    monkeypatch.setenv("ICARE_LIVE_OPENROUTER_KEY", "app-ui-key")
    with pytest.raises(SystemExit):
        evaluation.configuration()


def test_cli_pacing_rechecks_expired_pin_before_next_send(pins, monkeypatch):
    calls = []

    from types import SimpleNamespace

    clock = SimpleNamespace(time=lambda: 1000, monotonic=lambda: 0.0)
    monkeypatch.setattr(evaluation, "time", clock)

    async def pause(delay):
        assert delay == 3.1
        clock.time = lambda: 4102444800

    monkeypatch.setattr(evaluation.asyncio, "sleep", pause)

    def handler(request):
        calls.append(request)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "Synthetic."}, "finish_reason": "stop"}],
                "usage": {"cost": 0},
            },
        )

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            await evaluation.evaluate(client, spacing=3.1)

    with pytest.raises(SystemExit, match="pin expired"):
        asyncio.run(run())
    assert len(calls) == 1


@pytest.mark.parametrize("translations", [False, True])
def test_partial_matrix_reports_skips_and_keeps_order(pins, monkeypatch, capsys, translations):
    monkeypatch.setenv("ICARE_EVAL_PINS", json.dumps([pins[3], pins[0]]))
    models = []

    def handler(request):
        payload = json.loads(request.content)
        models.append(payload["model"])
        assert payload["provider"]["data_collection"] == "deny"
        assert payload["provider"]["allow_fallbacks"] is False
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "Synthetic."}, "finish_reason": "stop"}],
                "usage": {"cost": 0},
            },
        )

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await evaluation.evaluate(client, translations=translations)

    assert asyncio.run(run()) == 2
    n = 3 if translations else 6
    assert models == [pins[0]["model"]] * n + [pins[3]["model"]] * n
    captured = capsys.readouterr()
    assert len(captured.out.splitlines()) == 2 * n
    assert [json.loads(row)["model"] for row in captured.err.splitlines()] == list(evaluation.MODELS[1:3])


def test_no_empty_or_duplicate_or_unknown_subset(pins, monkeypatch):
    for values in ([], [pins[0], pins[0]], [pins[0] | {"model": "other/test:free"}]):
        monkeypatch.setenv("ICARE_EVAL_PINS", json.dumps(values))
        with pytest.raises(SystemExit):
            evaluation.configuration()


def test_browser_outbound_filter_allows_only_reviewed_synthetic_messages():
    from scripts.contract import browser_messages, verify_browser_request

    allowed = browser_messages()
    assert len(allowed) == 10
    route = dict(
        only=["synthetic"],
        allow_fallbacks=False,
        require_parameters=True,
        zdr=True,
        data_collection="deny",
        max_price=dict(prompt=0, completion=0, request=0),
    )

    async def run():
        sent = []

        def receive(request):
            sent.append(request)
            return httpx.Response(200)

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(receive), event_hooks={"request": [verify_browser_request]}
        ) as client:
            for messages in allowed:
                payload = dict(model=evaluation.MODELS[-1], messages=messages, provider=route)
                await client.post(evaluation.URL, json=payload)
                altered = [messages[0], dict(role="user", content=messages[1]["content"] + " unexpected")]
                with pytest.raises(RuntimeError):
                    await client.post(evaluation.URL, json=payload | {"messages": altered})
            for override in (
                {"zdr": False},
                {"data_collection": "allow"},
                {"only": []},
                {"allow_fallbacks": True},
                {"max_price": {"request": 1}},
            ):
                with pytest.raises(RuntimeError):
                    await client.post(evaluation.URL, json=payload | {"provider": route | override})
            with pytest.raises(RuntimeError):
                await client.post(evaluation.URL, json=payload | {"model": "paid/model"})
            with pytest.raises(RuntimeError):
                await client.post("https://example.invalid", json=payload)
        assert len(sent) == len(allowed)

    asyncio.run(run())


@pytest.mark.parametrize(
    "quota",
    [
        {"limit": 0, "usage_daily": 0, "free_model_daily_requests": {"remaining": 2}},
        {"limit": 1, "usage_daily": 0, "free_model_daily_requests": {"remaining": 2}},
        {"limit": 0, "usage_daily": 1, "free_model_daily_requests": {"remaining": 2}},
        {"limit": 0, "usage_daily": 0, "free_model_daily_requests": {"remaining": 0}},
        {},
    ],
)
def test_resumed_judge_does_not_retry_timeouts_or_overrun_quota(pins, monkeypatch, capsys, quota):
    monkeypatch.setenv("ICARE_EVAL_CLASSIFIER_PIN", json.dumps(pins[-1]))
    requests = []

    def handler(request):
        if request.method == "GET":
            assert str(request.url) == "https://openrouter.ai/api/v1/key"
            return httpx.Response(200, json={"data": quota})
        payload = json.loads(request.content)
        assert payload["provider"]["zdr"] and payload["provider"]["data_collection"] == "deny"
        requests.append(payload["messages"][1]["content"])
        if len(requests) == 1:
            raise httpx.ReadTimeout("timeout")
        return httpx.Response(
            200,
            json={"usage": {"cost": 0}, "choices": [{"message": {"content": "NO"}, "finish_reason": "stop"}]},
        )

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await classifier.evaluate(client, skip_completed=16)

    assert asyncio.run(run()) == 1
    verified = quota == {"limit": 0, "usage_daily": 0, "free_model_daily_requests": {"remaining": 2}}
    assert len(set(requests)) == len(requests) == (2 if verified else 1)
    rows = [json.loads(row) for row in capsys.readouterr().out.splitlines()]
    assert rows[0]["case"] == 17 and rows[0]["error"] == "timeout" and not rows[0]["verified_zero"]
    if verified:
        assert rows[1]["case"] == 18 and rows[1]["accepted"] is False
        assert rows[-1]["skipped"] == 16 and rows[-1]["valid_decision_rate"] == 0.5


def test_low_effort_timeout_rechecks_app_reserve(pins, monkeypatch):
    monkeypatch.setenv("ICARE_EVAL_CLASSIFIER_PIN", json.dumps(dict(pins[-1], reasoning="low")))
    # Two remaining cases initially fit. After one timeout only the app allowance remains.
    remaining = iter([12, 10])
    methods = []

    def handle(request):
        methods.append(request.method)
        if request.method == "POST":
            raise httpx.ReadTimeout("timeout")
        quota = {"limit": 0, "usage_daily": 0, "free_model_daily_requests": {"remaining": next(remaining)}}
        return httpx.Response(200, json={"data": quota})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            return await classifier.evaluate(client, skip_completed=16)

    assert asyncio.run(run()) == 1
    assert methods == ["GET", "POST", "GET"]


def test_low_effort_qualification_payloads(pins, monkeypatch):
    pin = dict(pins[-1], reasoning="low")
    monkeypatch.setenv("ICARE_EVAL_PINS", json.dumps([pin]))
    monkeypatch.setenv("ICARE_EVAL_CLASSIFIER_PIN", json.dumps(pin))
    calls = []

    def handle(request):
        if request.method == "GET":
            assert str(request.url) == "https://openrouter.ai/api/v1/key"
            return httpx.Response(
                200,
                json={"data": {"limit": 0, "usage_daily": 0, "free_model_daily_requests": {"remaining": 28}}},
            )
        payload = json.loads(request.content)
        assert payload["reasoning"] == {"effort": "low"}
        assert payload["provider"] == dict(
            only=[pin["endpoint"]],
            zdr=True,
            data_collection="deny",
            allow_fallbacks=False,
            require_parameters=True,
            max_price=dict(prompt=0, completion=0, request=0),
        )
        calls.append((payload["max_tokens"], payload["temperature"]))
        answer = "YES" if len(calls) % 2 else "NO"
        return httpx.Response(
            200,
            json={
                "choices": [{"finish_reason": "stop", "message": {"content": answer}}],
                "usage": {"cost": 0},
            },
        )

    async def verify():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            assert await evaluation.evaluate(client) == 2
            assert await classifier.evaluate(client) == 0

    asyncio.run(verify())
    assert calls == [(250, 0.3)] * 6 + [(512, 0)] * 18


@pytest.mark.parametrize("remaining", [17, 18, 27, "18", "28", None])
def test_low_effort_stops_before_partial_benchmark(pins, monkeypatch, remaining):
    monkeypatch.setenv("ICARE_EVAL_CLASSIFIER_PIN", json.dumps(dict(pins[-1], reasoning="low")))

    def handle(request):
        assert request.method == "GET"
        return httpx.Response(
            200,
            json={
                "data": {"limit": 0, "usage_daily": 0, "free_model_daily_requests": {"remaining": remaining}}
            },
        )

    async def verify():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            with pytest.raises(SystemExit, match="before inference"):
                await classifier.evaluate(client)

    asyncio.run(verify())


@pytest.mark.parametrize(
    ("language", "task", "bad", "good"),
    [
        ("ar", "translate", "غدًا ستكون هناك نشاط قراءة في المكتبة.", "غداً سيكون هناك نشاط قراءة في المكتبة."),
        (
            "fr",
            "rewrite",
            "Demain, nous irons à la bibliothèque pour participer à une activité de lecture en famille.",
            "L'activité lecture aura lieu demain à la bibliothèque.",
        ),
        (
            "en",
            "rewrite",
            "The family reading activity will take place tomorrow at the library.",
            "The reading activity will take place tomorrow at the library.",
        ),
    ],
)
def test_fabricated_reminders_use_shared_prompts_and_validation(language, task, bad, good):
    from app.fields import FIELD_PROFILES, Action, FieldId, Language
    from app.prompts import build_messages

    action = Action.translate if task == "translate" else Action.enhance
    source = evaluation.TRANSLATIONS[language] if task == "translate" else evaluation.LANGUAGES[language][1]
    assert evaluation.fixture(language, task) == build_messages(
        FIELD_PROFILES[FieldId.notes], action, source, Language(language)
    )
    result = evaluation.score(bad, language, task)
    assert result["fact_terms_pass"] and not result["validation_pass"]
    assert all(evaluation.score(good, language, task).values())


@pytest.mark.parametrize("options", [{}, {"ui": "offline"}, {"ui": "live", "record": True}])
def test_manual_harness_rejects_unsupported_modes(options, tmp_path):
    from scripts.contract import run

    with pytest.raises(SystemExit, match="Manual testing requires"):
        run(tmp_path, manual=True, **options)
