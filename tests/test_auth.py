"""Service-to-service authentication and request bounds. These run before any parsing."""

from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.main import create_app
from tests.conftest import AUTH, FakeProvider, body, make_settings

URL = "/internal/v1/text/assist"


def test_missing_credential_is_rejected_before_validation(client: TestClient, provider: FakeProvider) -> None:
    response = client.post(URL, content=b"{not json")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"
    assert provider.calls == []


def test_wrong_credential_is_rejected(client: TestClient, provider: FakeProvider) -> None:
    response = client.post(URL, json=body(), headers={"X-Internal-API-Key": "wrong"})
    assert response.status_code == 401
    assert provider.calls == []


def test_browser_bearer_token_is_not_a_credential(client: TestClient, provider: FakeProvider) -> None:
    response = client.post(URL, json=body(), headers={"Authorization": "Bearer some-portal-jwt"})
    assert response.status_code == 401
    assert provider.calls == []


def test_duplicate_credential_headers_are_rejected(client: TestClient) -> None:
    headers = [("X-Internal-API-Key", "test-service-key-0123456789"), ("X-Internal-API-Key", "other")]
    response = client.post(URL, json=body(), headers=headers)
    assert response.status_code == 401


def test_unconfigured_service_fails_closed() -> None:
    provider = FakeProvider()
    with TestClient(create_app(make_settings(internal_api_key=None), provider)) as client:
        response = client.post(URL, json=body(), headers=AUTH)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "service_not_configured"
    assert provider.calls == []


def test_empty_configured_key_fails_closed() -> None:
    provider = FakeProvider()
    with TestClient(create_app(make_settings(internal_api_key=SecretStr("")), provider)) as client:
        response = client.post(URL, json=body(), headers={"X-Internal-API-Key": ""})
    assert response.status_code == 503


def test_valid_credential_is_accepted(client: TestClient) -> None:
    assert client.post(URL, json=body(), headers=AUTH).status_code == 200


def test_health_needs_no_credential(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}


def test_unknown_paths_are_guarded_too(client: TestClient) -> None:
    assert client.get("/internal/v1/anything").status_code == 401
    assert client.get("/api/ai/v1/config").status_code == 401


def test_api_docs_are_not_exposed_outside_development(client: TestClient) -> None:
    for path in ("/docs", "/openapi.json", "/redoc"):
        assert client.get(path).status_code == 401
        assert client.get(path, headers=AUTH).status_code == 404


def test_declared_oversized_body_is_refused(client: TestClient, provider: FakeProvider) -> None:
    payload = b'{"text":"' + b"a" * 40_000 + b'"}'
    response = client.post(URL, content=payload, headers={**AUTH, "Content-Type": "application/json"})
    assert response.status_code == 413
    assert provider.calls == []


def test_streamed_oversized_body_is_refused(client: TestClient, provider: FakeProvider) -> None:
    def chunks():  # type: ignore[no-untyped-def]
        for _ in range(10):
            yield b"a" * 5_000

    response = client.post(URL, content=chunks(), headers={**AUTH, "Content-Type": "application/json"})
    assert response.status_code == 413
    assert provider.calls == []


def test_invalid_content_length_is_refused(client: TestClient) -> None:
    response = client.post(URL, content=b"{}", headers={**AUTH, "Content-Length": "abc"})
    assert response.status_code in (400, 413)
