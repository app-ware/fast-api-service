import pytest
from fastapi.testclient import TestClient

from app.config import RouteApproval
from app.provider import Completion
from tests.conftest import AUTH, FakeProvider, body


def route() -> RouteApproval:
    return RouteApproval(
        model="test/model:free",
        endpoint="test-endpoint",
        expires_at=4102444800,
        license_review="fixture",
        pricing_review="fixture",
        compatibility_review="fixture",
        privacy_review="fixture",
        free_open_source=True,
        strict_zdr=True,
        single_process_verified=True,
        rpm=10,
        daily=50,
        concurrent=2,
    )


@pytest.mark.parametrize(
    ("field", "context", "text"),
    [
        (
            "event.description",
            dict(actor="center", hasTitle=True, hasDate=True),
            "Join [EVENT_TITLE] on [EVENT_DATE].",
        ),
        ("album.notification", dict(actor="center", hasAlbumName=True, sendPush=True), "See [ALBUM_NAME]."),
    ],
)
def test_generated_tokens(
    client: TestClient, provider: FakeProvider, field: str, context: dict[str, object], text: str
) -> None:
    raw = body(fieldId=field, action="draft", text="", context=context)
    for invalid in [
        None,
        {},
        dict(context, hasLocation=False),
        dict(context, extra=True),
        dict(context, actor="student"),
    ]:
        assert (
            client.post(
                "/internal/v1/text/assist", headers=AUTH, json={**raw, "context": invalid}
            ).status_code
            == 422
        )
    assert not provider.calls
    for suggestion in [text.replace("[", "[["), text + text, "oops", "[CHILD]", text]:
        provider.reply = Completion(suggestion, "stop")
        response = client.post("/internal/v1/text/assist", headers=AUTH, json=raw)
        assert response.status_code == (200 if suggestion == text else 502)
