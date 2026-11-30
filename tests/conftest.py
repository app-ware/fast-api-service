"""Shared fixtures. Every test uses a fake provider and synthetic text - no network, no real data."""

import asyncio
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.config import Settings
from app.main import create_app
from app.provider import Completion

SERVICE_KEY = "test-service-key-0123456789"
AUTH = {"X-Internal-API-Key": SERVICE_KEY}


@dataclass
class FakeProvider:
    """Records every call. ``reply`` may be a Completion, an exception, or a callable of the messages."""

    reply: Completion | Exception | Callable[[list[dict[str, str]]], Completion] = field(
        default_factory=lambda: Completion(text="[CHILD] read a story.", finish_reason="stop")
    )
    delay: float = 0.0
    calls: list[dict[str, Any]] = field(default_factory=list)

    async def complete(self, messages: list[dict[str, str]], *, max_tokens: int) -> Completion:
        self.calls.append({"messages": messages, "max_tokens": max_tokens})
        if self.delay:
            await asyncio.sleep(self.delay)
        if isinstance(self.reply, Exception):
            raise self.reply
        if callable(self.reply):
            return self.reply(messages)
        return self.reply


def make_settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "app_env": "test",
        "internal_api_key": SecretStr(SERVICE_KEY),
        "provider_api_key": SecretStr("provider-key"),
        "provider_model": "test/model",
        "request_deadline_seconds": 5.0,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)  # type: ignore[call-arg]


@pytest.fixture
def provider() -> FakeProvider:
    return FakeProvider()


@pytest.fixture
def client(provider: FakeProvider) -> Iterator[TestClient]:
    with TestClient(create_app(make_settings(), provider)) as test_client:
        yield test_client


def body(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "fieldId": "dailyReport.remarks",
        "action": "enhance",
        "language": "en",
        "text": "[CHILD] red a story with [PERSON_1].",
        "facts": [],
    }
    payload.update(overrides)
    return payload
