"""Check every action boundary against the shared manifest, including disabled placements."""

import pytest
from fastapi.testclient import TestClient

from app.fields import POLICIES, Action
from tests.conftest import AUTH, FakeProvider, body

URL = "/internal/v1/text/assist"


@pytest.mark.parametrize("field", sorted(POLICIES))
def test_placement_rejections_do_not_reach_generation(
    field: str, client: TestClient, provider: FakeProvider
) -> None:
    policy = POLICIES[field]
    allowed = policy["actions"] if policy["enabled"] else []
    for action in Action:
        request = body(fieldId=field, action=action.value, text="" if action == Action.draft else "A story.")
        if action.value not in allowed:
            assert client.post(URL, json=request, headers=AUTH).status_code == 422
        for context in ({"centerId": "other"}, {"text": "unrelated"}, {"actor": {"form": "raw"}}):
            response = client.post(URL, json={**request, "context": context}, headers=AUTH)
            assert response.status_code == 422
            assert "unrelated" not in response.text
    assert not provider.calls
