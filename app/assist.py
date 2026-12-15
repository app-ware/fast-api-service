"""The Assist use case: validated request in, validated suggestion out.

No Nursery API client, database, roster, history or context builder exists in this service.
"""

import asyncio
import logging
import time
import uuid
from collections.abc import Awaitable, Callable

from app.config import Settings
from app.errors import AIError
from app.fields import FIELD_PROFILES, POLICIES, Action
from app.neutral_drafts import neutral_draft
from app.output import validate_output
from app.prompts import build_draft_messages, build_messages
from app.provider import ChatProvider
from app.schemas import AssistRequest, AssistResponse

logger = logging.getLogger("icare_ai.assist")


class ClientDisconnected(Exception):
    """The caller went away; the work was cancelled and no response is sent."""


async def generate(request: AssistRequest, settings: Settings, provider: ChatProvider) -> AssistResponse:
    request_id = str(uuid.uuid4())
    started = time.monotonic()
    outcome = "ok"
    tokens: tuple[int | None, int | None] = (None, None)
    cost: str | None = None
    try:
        profile = FIELD_PROFILES[request.fieldId]
        if request.action == Action.draft:
            if not request.context or not request.context.has_details:
                text = neutral_draft(request.fieldId, request.language)
                return AssistResponse(requestId=request_id, text=text, lang=request.language)
            messages = build_draft_messages(profile, request.context, request.language)
        else:
            messages = build_messages(profile, request.action, request.text, request.language)
        try:
            completion = await asyncio.wait_for(
                provider.complete(messages, max_tokens=profile.max_output_tokens),
                timeout=settings.request_deadline_seconds,
            )
        except TimeoutError as exc:
            raise AIError(
                504, "deadline_exceeded", "The suggestion took too long. Please try again."
            ) from exc
        cost = str(completion.cost) if completion.cost is not None else None
        tokens = (completion.input_tokens, completion.output_tokens)
        text = validate_output(
            completion,
            source=request.text,
            action=request.action,
            language=request.language,
            required=request.context.tokens(request.fieldId) if request.context else (),
        )

        if len(text) > POLICIES[request.fieldId]["maxChars"]:
            raise AIError(502, "output_too_long", "Suggestion is too long.")
        if POLICIES[request.fieldId]["editor"] == "input" and ("\n" in text or "\r" in text):
            raise AIError(502, "invalid_format", "Invalid suggestion format.")
        return AssistResponse(requestId=request_id, text=text, lang=request.language)
    except AIError as error:
        outcome = error.code
        raise
    except asyncio.CancelledError:
        outcome = "cancelled"
        raise
    except Exception as exc:
        # An unexpected error's message or traceback could quote text, so only its type is
        # recorded. Converting it here keeps it away from the server's traceback logging.
        outcome = "internal_error"
        logger.error("unexpected_error", extra={"request_id": request_id, "error_type": type(exc).__name__})
        raise AIError(500, "internal_error", "The writing service failed unexpectedly.") from None
    finally:
        # Metadata only: never the text, the prompt or the model's answer.
        logger.info(
            "assist",
            extra={
                "request_id": request_id,
                "field_id": request.fieldId.value,
                "action": request.action.value,
                "language": request.language.value,
                "input_chars": len(request.text),
                "outcome": outcome,
                "cost_usd": cost,
                "input_tokens": tokens[0],
                "output_tokens": tokens[1],
                "latency_ms": round((time.monotonic() - started) * 1000),
            },
        )


async def run_unless_disconnected[T](
    work: Awaitable[T],
    is_disconnected: Callable[[], Awaitable[bool]],
    *,
    poll_seconds: float = 0.25,
) -> T:
    """Runs ``work`` and cancels it as soon as the caller disconnects (the Nursery API aborts its
    request when the user cancels), so an abandoned suggestion stops consuming the provider."""
    task = asyncio.ensure_future(work)
    try:
        while True:
            done, _ = await asyncio.wait({task}, timeout=poll_seconds)
            if done:
                return task.result()
            if await is_disconnected():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
                raise ClientDisconnected
    finally:
        if not task.done():
            task.cancel()
