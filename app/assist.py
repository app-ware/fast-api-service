"""The Assist use case: validated request in, validated suggestion out.

No Nursery API client, database, roster, history or context builder exists in this service.
"""

import asyncio
import logging
import time
import uuid
from collections.abc import Awaitable, Callable

from app.classifier import classifier_messages, decision
from app.config import Settings
from app.errors import AIError
from app.fields import FIELD_PROFILES, POLICIES, Action
from app.grounding import grounded, grounded_choices
from app.neutral_drafts import neutral_draft
from app.output import validate_output
from app.prompts import build_draft_messages, build_messages
from app.provider import ChatProvider, Completion
from app.schemas import AssistRequest, AssistResponse

logger = logging.getLogger("icare_ai.assist")


class ClientDisconnected(Exception):
    """The caller went away; the work was cancelled and no response is sent."""


async def generate(request: AssistRequest, settings: Settings, provider: ChatProvider) -> AssistResponse:
    request_id = str(uuid.uuid4())
    started = time.monotonic()
    deadline = asyncio.get_running_loop().time() + settings.request_deadline_seconds
    outcome = "ok"
    successful_model: str | None = None
    tokens: tuple[int | None, int | None] = (None, None)
    cost: str | None = None
    try:
        profile = FIELD_PROFILES[request.fieldId]
        max_tokens = profile.max_output_tokens
        if settings.provider_max_tokens is not None:
            max_tokens = min(max_tokens, settings.provider_max_tokens)
        generation_deadline = deadline
        choices: tuple[str, ...] = ()
        if request.action == Action.draft:
            if not request.context or not request.context.has_details:
                text = neutral_draft(request.fieldId, request.language)
                return AssistResponse(requestId=request_id, text=text, lang=request.language)
            provider.require_classifier()
            generation_deadline -= min(
                settings.classifier_reserve_seconds, settings.request_deadline_seconds / 2
            )
            choices = grounded_choices(request.fieldId, request.context, request.language)
            messages = build_draft_messages(profile, request.context, request.language, choices)
        else:
            messages = build_messages(profile, request.action, request.text, request.language)

        def usable(answer: Completion) -> str:
            text = validate_output(
                answer,
                source=request.text,
                action=request.action,
                language=request.language,
                required=request.context.tokens(request.fieldId) if request.context else (),
            )
            if len(text) > POLICIES[request.fieldId]["maxChars"]:
                raise AIError(502, "output_too_long", "Suggestion is too long.")
            if POLICIES[request.fieldId]["editor"] == "input" and ("\n" in text or "\r" in text):
                raise AIError(502, "invalid_format", "Invalid suggestion format.")
            if request.action == Action.draft and not grounded(text, request.fieldId, choices):
                raise AIError(502, "unsupported_content", "The suggestion could not be verified.")
            return text

        def check_answer(answer: Completion) -> None:
            usable(answer)

        try:
            async with asyncio.timeout_at(generation_deadline):
                completion = await provider.complete(
                    messages,
                    max_tokens=max_tokens,
                    deadline=generation_deadline,
                    request_id=request_id,
                    check=check_answer,
                )
        except TimeoutError as exc:
            raise AIError(
                504, "deadline_exceeded", "The suggestion took too long. Please try again."
            ) from exc
        cost = str(completion.cost) if completion.cost is not None else None
        tokens = (completion.input_tokens, completion.output_tokens)
        # Checked again here, so a provider that ignores ``check`` cannot bypass validation.
        text = usable(completion)
        if request.action == Action.draft and request.context:
            review = classifier_messages(
                field=request.fieldId.value,
                action=request.action.value,
                language=request.language.value,
                source="",
                context=request.context.root,
                candidate=text,
            )

            def check_verdict(answer: Completion) -> None:
                # Another reviewer may replace an unusable verdict. A clear NO is final.
                if decision(answer.text, answer.finish_reason) is None:
                    raise AIError(502, "classifier_invalid", "The suggestion could not be verified.")

            try:
                async with asyncio.timeout_at(deadline):
                    verdict = await provider.complete(
                        review,
                        max_tokens=settings.classifier_max_tokens,
                        deadline=deadline,
                        request_id=request_id,
                        classifier=True,
                        check=check_verdict,
                    )
            except TimeoutError as exc:
                raise AIError(504, "deadline_exceeded", "The suggestion took too long.") from exc
            accepted = decision(verdict.text, verdict.finish_reason)
            if accepted is not True:
                code = "classifier_rejected" if accepted is False else "classifier_invalid"
                raise AIError(502, code, "The suggestion could not be verified.")
        if asyncio.get_running_loop().time() >= deadline:
            raise AIError(504, "deadline_exceeded", "The suggestion took too long.")
        successful_model = completion.model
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
                "successful_model": successful_model,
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
