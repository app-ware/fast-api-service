"""ASGI guard for every route except the public allowlist (``/health``, and API docs in development).

Runs before routing, JSON parsing and schema validation, so an unauthenticated caller can neither
probe the schema nor make the service read a large body:

1. the service must be configured with a credential (otherwise 503, fail closed);
2. ``X-Internal-API-Key`` must match it (constant-time comparison, otherwise 401);
3. the body must stay within ``max_request_bytes`` (otherwise 413).
"""

import hmac
import json
from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any

from app.config import Settings
from app.errors import AIError, service_not_configured, unauthorized

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

API_KEY_HEADER = b"x-internal-api-key"


async def send_error(send: Send, error: AIError) -> None:
    body = json.dumps({"error": {"code": error.code, "message": error.message}}).encode()
    await send(
        {
            "type": "http.response.start",
            "status": error.status,
            "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())],
        }
    )
    await send({"type": "http.response.body", "body": body})


def credential_error(settings: Settings, headers: list[tuple[bytes, bytes]]) -> AIError | None:
    expected = settings.internal_api_key.get_secret_value() if settings.internal_api_key else ""
    if not expected:
        return service_not_configured()
    supplied = [value for name, value in headers if name.lower() == API_KEY_HEADER]
    if len(supplied) != 1 or not hmac.compare_digest(supplied[0], expected.encode()):
        return unauthorized()
    return None


class InternalGuardMiddleware:
    """Guards every HTTP path except an explicit public allowlist (fail closed for new routes)."""

    def __init__(self, app: ASGIApp, settings: Settings, public_paths: frozenset[str]) -> None:
        self.app = app
        self.settings = settings
        self.public_paths = public_paths

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope.get("path") in self.public_paths:
            await self.app(scope, receive, send)
            return

        headers: list[tuple[bytes, bytes]] = list(scope.get("headers", []))
        error = credential_error(self.settings, headers)
        if error is not None:
            await send_error(send, error)
            return

        limit = self.settings.max_request_bytes
        too_large = AIError(413, "request_too_large", "The request is too large.")
        for name, value in headers:
            if name.lower() == b"content-length":
                try:
                    declared = int(value)
                except ValueError:
                    await send_error(send, AIError(400, "invalid_request", "The request is invalid."))
                    return
                if declared > limit:
                    await send_error(send, too_large)
                    return

        # Read the (small) body here, bounded, then replay it. Chunked bodies without a length are
        # covered too. Later receive() calls go to the server, so disconnects are still seen.
        chunks: list[bytes] = []
        received = 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            received += len(chunk)
            if received > limit:
                await send_error(send, too_large)
                return
            chunks.append(chunk)
            if not message.get("more_body", False):
                break

        body = b"".join(chunks)
        replayed = False

        async def replay_receive() -> Message:
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        await self.app(scope, replay_receive, send)
