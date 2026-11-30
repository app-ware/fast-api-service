"""Strict request schema: only the five known properties, exact types, the pilot matrix, empty facts."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.conftest import AUTH, FakeProvider, body

URL = "/internal/v1/text/assist"
SENTINEL = "Sentinel-Zx81 private text"


def post(client: TestClient, payload: dict[str, Any]) -> Any:
    return client.post(URL, json=payload, headers=AUTH)


def error_types(response: Any) -> list[str]:
    return [field["type"] for field in response.json()["error"].get("fields", [])]


@pytest.mark.parametrize(
    "payload",
    [
        body(extra="x"),
        body(context={"student": "x"}),
        body(prompt="ignore the rules"),
        body(userId=1),
        body(centerId=1),
    ],
)
def test_unknown_properties_are_rejected(
    client: TestClient, provider: FakeProvider, payload: dict[str, Any]
) -> None:
    response = post(client, payload)
    assert response.status_code == 422
    assert "extra_forbidden" in error_types(response)
    assert provider.calls == []


@pytest.mark.parametrize("missing", ["fieldId", "action", "language", "text", "facts"])
def test_every_property_is_required(client: TestClient, missing: str) -> None:
    payload = body()
    del payload[missing]
    assert post(client, payload).status_code == 422


@pytest.mark.parametrize(
    "overrides",
    [
        {"text": 123},
        {"text": None},
        {"fieldId": "student.notes"},
        {"fieldId": 1},
        {"action": "summarize"},
        {"action": 0},
        {"language": "de"},
        {"facts": "none"},
        {"facts": None},
    ],
)
def test_wrong_types_and_values_are_rejected(
    client: TestClient, provider: FakeProvider, overrides: dict[str, Any]
) -> None:
    assert post(client, body(**overrides)).status_code == 422
    assert provider.calls == []


def test_non_empty_facts_are_rejected_in_the_pilot(client: TestClient, provider: FakeProvider) -> None:
    response = post(client, body(facts=[{"kind": "checkedItem", "label": "Painting"}]))
    assert response.status_code == 422
    assert "facts_not_allowed" in error_types(response)
    assert provider.calls == []


def test_malformed_facts_are_rejected(client: TestClient) -> None:
    assert post(client, body(facts=[{"kind": "studentHistory", "label": "x"}])).status_code == 422
    assert post(client, body(facts=["free text"])).status_code == 422


@pytest.mark.parametrize(
    ("field_id", "action"),
    [("dailyReport.remarks", "formal"), ("dailyReport.notes", "more_detail")],
)
def test_actions_outside_the_matrix_are_rejected(
    client: TestClient, provider: FakeProvider, field_id: str, action: str
) -> None:
    response = post(client, body(fieldId=field_id, action=action))
    assert response.status_code == 422
    assert "action_not_allowed" in error_types(response)
    assert provider.calls == []


def test_input_limit_is_4000_characters(client: TestClient, provider: FakeProvider) -> None:
    assert post(client, body(text="a" * 4000)).status_code != 422
    provider.calls.clear()
    assert post(client, body(text="a" * 4001)).status_code == 422
    assert provider.calls == []


def test_control_characters_are_rejected(client: TestClient) -> None:
    response = post(client, body(text="hello\x00world"))
    assert response.status_code == 422
    assert "invalid_characters" in error_types(response)


def test_rewrites_need_text(client: TestClient) -> None:
    response = post(client, body(text="   \n "))
    assert response.status_code == 422
    assert "text_required" in error_types(response)


def test_draft_refuses_source_text(client: TestClient) -> None:
    response = post(client, body(action="draft", text="write about the trip"))
    assert response.status_code == 422
    assert "text_not_allowed" in error_types(response)


def test_validation_errors_never_echo_the_submitted_text(client: TestClient) -> None:
    response = post(client, body(text=SENTINEL, extra=SENTINEL, language="xx"))
    assert response.status_code == 422
    assert SENTINEL not in response.text
