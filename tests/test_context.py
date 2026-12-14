"""Draft contract and privacy checks using synthetic form inputs."""

import json
import logging
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.provider import Completion
from tests.conftest import AUTH, FakeProvider, body

URL = "/internal/v1/text/assist"
SENTINEL = "Private-Zx81"


def draft(**overrides: Any) -> dict[str, Any]:
    data = body(action="draft")
    del data["text"]
    return {**data, **overrides}


@pytest.mark.parametrize(
    ("language", "reply"),
    [
        ("en", "Your child was happy this morning."),
        ("fr", "Votre enfant était de bonne humeur ce matin."),
        ("ar", "كان طفلكم سعيدًا هذا الصباح."),
    ],
)
def test_partial_context_uses_one_call(
    client: TestClient, provider: FakeProvider, language: str, reply: str
) -> None:
    provider.reply = Completion(text=reply, finish_reason="stop")
    payload = draft(language=language, context={"moodMorning": "happy"})
    response = client.post(URL, json=payload, headers=AUTH)
    assert response.status_code == 200
    assert response.json()["text"] == reply
    assert response.json()["lang"] == language
    assert len(provider.calls) == 1
    system, user = provider.calls[0]["messages"]
    assert "warm" in system["content"]
    assert "At most 4 sentences" in system["content"]
    assert json.loads(user["content"]) == {"actor": "student", "moodMorning": "happy"}


def test_complete_context_is_data_only(
    client: TestClient, provider: FakeProvider, caplog: pytest.LogCaptureFixture
) -> None:
    context = {
        "actor": "student",
        "moodMorning": "happy",
        "moodNoon": "neutral",
        "moodAfternoon": "sad",
        "breakfast": "all",
        "lunch": "half",
        "snack": "nothing",
        "water": "all",
        "milk": "half",
        "slept": True,
    }
    provider.reply = Completion(text="Your child slept and ate half of lunch.", finish_reason="stop")
    with caplog.at_level(logging.INFO):
        response = client.post(URL, json=draft(context=context, text=""), headers=AUTH)
    assert response.status_code == 200
    assert len(provider.calls) == 1
    assert json.loads(provider.calls[0]["messages"][1]["content"]) == context
    assert "moodMorning" not in str([record.__dict__ for record in caplog.records])


@pytest.mark.parametrize("context", [{}, {"actor": "student"}])
def test_no_details_is_neutral(client: TestClient, provider: FakeProvider, context: dict[str, str]) -> None:
    response = client.post(URL, json=draft(context=context), headers=AUTH)
    assert response.status_code == 200
    assert "No observation details" in response.json()["text"]
    assert not provider.calls


@pytest.mark.parametrize(
    "payload",
    [
        draft(context={SENTINEL: "happy"}),
        draft(context={"actor": SENTINEL}),
        draft(context={"studentId": 123}),
        draft(context={"temperature": 37.5}),
        draft(context={"hygiene": 2}),
        draft(context={"moodMorning": SENTINEL}),
        draft(context={"milk": {"name": SENTINEL}}),
        draft(context={"water": None}),
        draft(context={"slept": "true"}),
        draft(context={"slept": 1}),
        draft(context={"slept": False}),
        draft(context=None),
        draft(context=[]),
        draft(context={"lunch": "half"}, text=SENTINEL),
        draft(fieldId="dailyReport.notes", context={"lunch": "half"}),
        body(context={"lunch": "half"}),
    ],
)
def test_invalid_context_never_reaches_model(
    client: TestClient, provider: FakeProvider, payload: dict[str, Any]
) -> None:
    response = client.post(URL, json=payload, headers=AUTH)
    assert response.status_code == 422
    assert SENTINEL not in response.text
    assert not provider.calls


@pytest.mark.parametrize("reply", ["Your child slept for 3 hours.", "[CHILD] slept."])
def test_drafts_keep_output_guards(client: TestClient, provider: FakeProvider, reply: str) -> None:
    provider.reply = Completion(text=reply, finish_reason="stop")
    response = client.post(URL, json=draft(context={"slept": True}), headers=AUTH)
    assert response.status_code == 502
    assert len(provider.calls) == 1
