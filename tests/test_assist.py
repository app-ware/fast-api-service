"""The Assist flow with a fake provider: matrix coverage, limits, output checks and safe errors."""

import logging
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.errors import AIError
from app.fields import FIELD_PROFILES, Action, FieldId
from app.provider import Completion
from tests.conftest import AUTH, FakeProvider, body

URL = "/internal/v1/text/assist"
SENTINEL = "Sentinel-Qw42 private note"

REWRITE_PAIRS = [
    (field_id.value, action.value)
    for field_id, profile in FIELD_PROFILES.items()
    for action in sorted(profile.actions, key=lambda a: a.value)
    if action != Action.draft and field_id != FieldId.certificate_description
]


def post(client: TestClient, payload: dict[str, Any]) -> Any:
    return client.post(URL, json=payload, headers=AUTH)


def test_matrix_is_exactly_the_approved_pilot() -> None:
    assert {a.value for a in FIELD_PROFILES[FieldId.remarks].actions} == {
        "enhance",
        "shorten",
        "warmer",
        "more_detail",
        "translate",
        "draft",
    }
    assert {a.value for a in FIELD_PROFILES[FieldId.notes].actions} == {
        "enhance",
        "shorten",
        "warmer",
        "formal",
        "translate",
        "draft",
    }
    assert set(FIELD_PROFILES) == set(FieldId) and len(FieldId) == 25


@pytest.mark.parametrize(("field_id", "action"), REWRITE_PAIRS)
def test_every_supported_rewrite_pair_generates_once(
    client: TestClient, provider: FakeProvider, field_id: str, action: str
) -> None:
    language = "fr" if action == "translate" else "en"
    provider.reply = Completion(
        text="[CHILD] a lu une histoire." if language == "fr" else "[CHILD] read a story.",
        finish_reason="stop",
    )
    response = post(
        client, body(fieldId=field_id, action=action, language=language, text="[CHILD] read a story.")
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert set(data) == {"requestId", "text", "lang"}
    assert data["lang"] == language
    assert len(provider.calls) == 1
    expected_tokens = FIELD_PROFILES[FieldId(field_id)].max_output_tokens
    assert provider.calls[0]["max_tokens"] == expected_tokens


def test_prompt_contains_only_the_field_text(client: TestClient, provider: FakeProvider) -> None:
    post(client, body(text="[CHILD] read a story."))
    messages = provider.calls[0]["messages"]
    assert [m["role"] for m in messages] == ["system", "user"]
    user = messages[1]["content"]
    assert user.startswith("<staff_text>\n[CHILD] read a story.\n</staff_text>")
    assert "<context>" not in user
    joined = " ".join(m["content"] for m in messages)
    for leaked in ("recent", "roster", "checklist", "broadcast", "teacher notes", "student_id", "classId"):
        assert leaked not in joined.lower()


def test_more_detail_prompt_forbids_new_facts(client: TestClient, provider: FakeProvider) -> None:
    post(client, body(action="more_detail", text="[CHILD] read."))
    task = provider.calls[0]["messages"][1]["content"]
    assert "You have no additional facts" in task
    assert "Do not add any event, activity, achievement, observation" in task


def test_more_detail_cannot_add_numbers_that_are_not_in_the_text(
    client: TestClient, provider: FakeProvider
) -> None:
    provider.reply = Completion(text="[CHILD] read 3 stories at 10:30.", finish_reason="stop")
    response = post(client, body(action="more_detail", text="[CHILD] read a story."))
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "unsupported_content"


def test_numbers_already_in_the_text_are_kept(client: TestClient, provider: FakeProvider) -> None:
    provider.reply = Completion(text="[CHILD] slept for 2 hours.", finish_reason="stop")
    assert post(client, body(action="more_detail", text="[CHILD] slept 2 hours")).status_code == 200


def test_arabic_digits_count_as_the_same_number(client: TestClient, provider: FakeProvider) -> None:
    provider.reply = Completion(text="نام [CHILD] لمدة ٢ ساعة.", finish_reason="stop")
    response = post(client, body(action="enhance", language="ar", text="نام [CHILD] 2 ساعة"))
    assert response.status_code == 200


def test_translate_targets_the_requested_language(client: TestClient, provider: FakeProvider) -> None:
    provider.reply = Completion(text="قرأ [CHILD] قصة.", finish_reason="stop")
    response = post(client, body(action="translate", language="ar", text="[CHILD] read a story."))
    assert response.status_code == 200
    assert "into Arabic" in provider.calls[0]["messages"][1]["content"]
    assert response.json()["lang"] == "ar"


def test_wrong_language_output_is_rejected(client: TestClient, provider: FakeProvider) -> None:
    provider.reply = Completion(text="[CHILD] read a story.", finish_reason="stop")
    response = post(client, body(action="translate", language="ar", text="[CHILD] read a story."))
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "wrong_language"


@pytest.mark.parametrize(
    ("reply", "code"),
    [
        (
            Completion(text="[CHILD] read a story with [PERSON_7].", finish_reason="stop"),
            "unexpected_placeholder",
        ),
        (Completion(text="[TEACHER] read a story.", finish_reason="stop"), "unexpected_placeholder"),
        (Completion(text="   ", finish_reason="stop"), "empty_output"),
        (Completion(text="[CHILD] read a st", finish_reason="length"), "output_truncated"),
        (Completion(text="a" * 4001, finish_reason="stop"), "output_too_long"),
    ],
)
def test_unsafe_or_incomplete_output_is_rejected(
    client: TestClient, provider: FakeProvider, reply: Completion, code: str
) -> None:
    provider.reply = reply
    response = post(client, body())
    assert response.status_code == 502
    assert response.json()["error"]["code"] == code


def test_wrapping_quotes_and_echoed_tags_are_removed(client: TestClient, provider: FakeProvider) -> None:
    provider.reply = Completion(text='<staff_text>"[CHILD] read a story."</staff_text>', finish_reason="stop")
    assert post(client, body()).json()["text"] == "[CHILD] read a story."


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (AIError(504, "model_timeout", "x"), 504, "model_timeout"),
        (AIError(503, "model_busy", "x"), 503, "model_busy"),
        (AIError(502, "model_malformed_output", "x"), 502, "model_malformed_output"),
    ],
)
def test_provider_failures_are_sanitized(
    client: TestClient, provider: FakeProvider, error: AIError, status: int, code: str
) -> None:
    provider.reply = error
    response = post(client, body(text=SENTINEL))
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert SENTINEL not in response.text


def test_unexpected_exceptions_are_sanitized(client: TestClient, provider: FakeProvider) -> None:
    provider.reply = RuntimeError(f"provider said: {SENTINEL}")
    response = post(client, body(text=SENTINEL))
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert SENTINEL not in response.text


def test_request_deadline_is_enforced(provider: FakeProvider) -> None:
    from app.main import create_app
    from tests.conftest import make_settings

    provider.delay = 1.0
    with TestClient(create_app(make_settings(request_deadline_seconds=0.05), provider)) as client:
        response = post(client, body())
    assert response.status_code == 504
    assert response.json()["error"]["code"] == "deadline_exceeded"


def test_logs_never_contain_text_or_answers(
    client: TestClient, provider: FakeProvider, caplog: pytest.LogCaptureFixture
) -> None:
    provider.reply = Completion(text=f"[CHILD] {SENTINEL} answer.", finish_reason="stop")
    with caplog.at_level(logging.DEBUG):
        post(client, body(text=f"[CHILD] {SENTINEL}."))
        provider.reply = RuntimeError(SENTINEL)
        post(client, body(text=f"[CHILD] {SENTINEL}."))
    for record in caplog.records:
        assert SENTINEL not in record.getMessage()
        assert SENTINEL not in str(record.__dict__)
    assert any(getattr(r, "outcome", None) == "ok" for r in caplog.records)
