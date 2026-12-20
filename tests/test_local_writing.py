"""The manual fixture drives the same strict request and output boundaries without model I/O."""

import pytest
from fastapi.testclient import TestClient

from app.fields import POLICIES, Language
from app.main import create_app
from app.provider import OpenAICompatibleProvider
from scripts.local_writing import LocalWriting
from tests.conftest import AUTH, body, make_settings

PATH = "/internal/v1/text/assist"
READY = "/internal/v1/text/readiness"
HEADERS = {**AUTH, "X-ICare-Synthetic": "development"}
DEV = make_settings(app_env="development", provider_model="", provider_api_key=None)


def test_mock_cannot_be_activated_by_app_settings():
    for env in ("production", "test"):
        with pytest.raises(ValueError):
            create_app(make_settings(app_env=env), LocalWriting(), local_mock=True)
    with pytest.raises(ValueError):
        create_app(DEV, local_mock=True)
    with TestClient(create_app(DEV)) as client:
        state = client.get(READY, headers=AUTH).json()
        assert state["configured"] is False and "mocked" not in state


@pytest.mark.parametrize("host", ["10.0.0.7", "127.0.0.1"])
def test_requires_valid_service_key_loopback_and_synthetic_session(host):
    with TestClient(create_app(DEV, LocalWriting(), local_mock=True), client=(host, 1234)) as client:
        assert client.post(PATH, json=body()).status_code == 401
        assert client.post(PATH, json=body(), headers=AUTH).status_code == 403
        assert client.post(PATH, json=body(), headers=HEADERS).status_code == (
            200 if host == "127.0.0.1" else 403
        )
        state = client.get(READY, headers=AUTH).json()
        assert all(
            state[k] is True for k in ("configured", "classifierConfigured", "mocked", "syntheticOnly")
        )


@pytest.mark.parametrize("language", list(Language))
def test_mock_all_actions_without_network(language, monkeypatch):
    async def refuse(*args, **kwargs):
        pytest.fail("External request attempted")

    monkeypatch.setattr(OpenAICompatibleProvider, "complete", refuse)
    contexts = {
        "dailyReport.remarks": {"actor": "student", "moodMorning": "happy", "lunch": "half", "slept": True},
        "event.description": {"actor": "center", "hasTitle": True, "hasDate": True, "hasLocation": True},
        "album.notification": {"actor": "center", "hasAlbumName": True, "sendPush": True},
    }
    source = {
        "ar": "شارك [CHILD] في الرسم صباحًا مع زملاء الصف.",
        "fr": "[CHILD] a participé au dessin avec la classe.",
        "en": "[CHILD] participated in drawing with the class.",
    }[language]
    count = 0
    with TestClient(create_app(DEV, LocalWriting(), local_mock=True), client=("127.0.0.1", 1234)) as client:
        for field, policy in POLICIES.items():
            for action in policy["actions"]:
                payload = body(
                    fieldId=field,
                    action=action,
                    text="" if action == "draft" else source,
                    language=language.value,
                )
                if action == "draft" and field in contexts:
                    payload["context"] = contexts[field]
                response = client.post(PATH, json=payload, headers=HEADERS)
                if not policy["enabled"]:
                    assert response.status_code == 422
                    continue
                assert response.status_code == 200, (
                    field,
                    action,
                    response.status_code,
                    response.json().get("error"),
                )
                result = response.json()
                assert result["lang"] == language.value and result["text"]
                if "draftSubject" in policy and action == "draft":
                    assert result["text"].count(policy["draftSubject"]) == 1
                count += 1
    assert count == 101


@pytest.mark.parametrize(
    "reply",
    [
        "Your child was happy this morning.",
        "[CHILD_7] was happy this morning.",
        "[CHILD] was happy this morning and [CHILD] slept.",
        "[CHILD] painted a picture.",
    ],
)
def test_only_issued_grounded_subject_reaches_review(reply, client, provider):
    from app.provider import Completion

    provider.reply = Completion(reply, "stop")
    response = client.post(
        PATH, headers=AUTH, json=body(action="draft", text="", context={"moodMorning": "happy"})
    )
    assert response.status_code == 502 and not provider.reviews


@pytest.mark.parametrize("mode", ["synthetic-only", "live-synthetic"])
@pytest.mark.parametrize("environment", ["staging", "production", "test"])
def test_local_launcher_requires_development(monkeypatch, mode, environment):
    from scripts import local_writing

    monkeypatch.setenv("ICARE_LOCAL_WRITING", mode)
    monkeypatch.setenv("NODE_ENV", environment)
    monkeypatch.setattr("sys.argv", ["local_writing", "--check"])
    monkeypatch.setattr(local_writing, "Settings", lambda: DEV)
    with pytest.raises(SystemExit, match="development"):
        local_writing.main()
    monkeypatch.setenv("NODE_ENV", "development")
    monkeypatch.setattr(local_writing, "Settings", lambda: make_settings(app_env="production"))
    with pytest.raises(SystemExit, match="development"):
        local_writing.main()


@pytest.mark.parametrize("key", ["", "provider-key", "test-service-key-0123456789", "not a key"])
def test_live_launcher_refuses_missing_or_reused_key(monkeypatch, key):
    import asyncio

    from scripts.local_writing import check_live

    monkeypatch.setenv("ICARE_LIVE_OPENROUTER_KEY", key)
    with pytest.raises(SystemExit, match="separate"):
        asyncio.run(check_live(make_settings(app_env="development")))


@pytest.mark.parametrize("judge", [False, True])
def test_live_development_uses_existing_route_and_review_rules(monkeypatch, judge, capsys):
    import asyncio

    import httpx

    from scripts.local_writing import check_live
    from tests.test_expansion import route

    for name in ("OPENROUTER_API_KEY", "ICARE_EVAL_OPENROUTER_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ICARE_LIVE_OPENROUTER_KEY", "isolated-ui-key")
    monkeypatch.setattr(httpx.AsyncClient, "send", lambda *_: pytest.fail("unexpected model request"))
    approved = route()
    settings = make_settings(
        app_env="development",
        classifier_model=approved.model,
        classifier_approval=approved if judge else None,
    )
    with pytest.raises(SystemExit, match="No eligible generation"):
        asyncio.run(check_live(settings))
    settings.route_approvals = [approved]
    settings.provider_openrouter_privacy = False
    with pytest.raises(SystemExit, match="No eligible generation"):
        asyncio.run(check_live(settings))
    settings.provider_openrouter_privacy = True
    live = asyncio.run(check_live(settings))
    assert live.provider_api_key.get_secret_value() == "isolated-ui-key"
    assert settings.provider_api_key.get_secret_value() == "provider-key"
    assert "isolated-ui-key" not in capsys.readouterr().out
    with TestClient(create_app(live), client=("127.0.0.1", 1234)) as client:
        state = client.get(READY, headers=AUTH).json()
        assert state["syntheticOnly"] and state["configured"] and "mocked" not in state
        assert state["classifierConfigured"] is judge
        assert client.post(PATH, headers=AUTH, json=body()).status_code == 403


@pytest.mark.parametrize("app_env", ["production", "staging", "test"])
def test_local_credential_never_used_outside_development(app_env):
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        make_settings(app_env=app_env, provider_credential_source="live-dpapi")


@pytest.mark.parametrize("available", [True, False])
def test_regular_startup_uses_only_dedicated_credential(monkeypatch, tmp_path, caplog, available):
    from pydantic import SecretStr

    from app import config

    def load():
        if not available:
            raise OSError("hidden-failure-detail")
        return SecretStr("dedicated-test-value")

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AI_APP_ENV", "development")
    monkeypatch.setenv("AI_PROVIDER_ENABLED", "true")
    monkeypatch.setenv("AI_PROVIDER_CREDENTIAL_SOURCE", "live-dpapi")
    monkeypatch.setenv("AI_PROVIDER_API_KEY", "ignored-test-value")
    monkeypatch.setattr(config, "_live_key", load)
    s = config.get_settings.__wrapped__()
    assert s.provider_api_key == (SecretStr("dedicated-test-value") if available else None)
    for value in ("hidden-failure-detail", "dedicated-test-value", "ignored-test-value"):
        assert value not in caplog.text + repr(s)


@pytest.mark.parametrize(
    "settings",
    [{"provider": "unsupported"}, {"provider_credential_source": "arbitrary"}, {"classifier_max_tokens": 0}],
)
def test_invalid_service_config(settings):
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        make_settings(**settings)
