"""Send one fixed fabricated sentence to each configured development route and report safe metadata.

Spends one free request per route, or two with --review. Never prints keys, prompts or answers.
Run from the FastAPI root: .\\.venv\\Scripts\\python.exe -m scripts.check_dev_routes [--review]
"""

import argparse
import asyncio
import json
import time
from collections import defaultdict
from typing import Any

import httpx

from app.admission import Admission
from app.classifier import classifier_messages, decision
from app.config import Settings, get_settings
from app.errors import AIError
from app.fields import FIELD_PROFILES, Action, FieldId, Language
from app.output import validate_output
from app.prompts import build_messages
from app.provider import OpenAICompatibleProvider, ProviderFailure

SOURCE = "[CHILD] red a story."


async def attempt(settings: Settings, route: Admission, role: str) -> dict[str, Any]:
    """One request through the real request builder and error mapping, with no fallback or retry."""
    seen: dict[str, Any] = {}

    async def inspect(response: httpx.Response) -> None:
        await response.aread()
        seen["status"] = response.status_code
        if response.status_code >= 400:
            try:
                metadata = response.json()["error"].get("metadata") or {}
                seen["metadata_fields"] = sorted(metadata)
                seen["limit_source"] = metadata.get("limit_source")
                # Written by the router itself when no endpoint qualifies. Contains no request text.
                for key in ("failed_routing_step", "ineligibility_reasons"):
                    if key in metadata:
                        seen[key] = metadata[key]
            except (ValueError, KeyError, TypeError, AttributeError):
                seen["metadata_fields"] = None
            seen["retry_after"] = response.headers.get("Retry-After")

    review = role == "classification"
    if review:
        messages = classifier_messages(
            field="dailyReport.remarks",
            action="draft",
            language="en",
            source="",
            context={"actor": "student", "moodMorning": "happy"},
            candidate="[CHILD] was happy this morning.",
        )
        tokens = settings.classifier_max_tokens
    else:
        profile = FIELD_PROFILES[FieldId.remarks]
        messages = build_messages(profile, Action.enhance, SOURCE, Language.en)
        tokens = min(profile.max_output_tokens, settings.provider_max_tokens or profile.max_output_tokens)
    client = httpx.AsyncClient(follow_redirects=False, trust_env=False, event_hooks={"response": [inspect]})
    # A separate provider per attempt keeps one route's limit from hiding another's result.
    provider = OpenAICompatibleProvider(settings, client)
    started = time.monotonic()
    try:
        result = await provider._send(route, messages, tokens, settings.provider_timeout_seconds, review)
        seen |= {"finish": result.finish_reason, "output_tokens": result.output_tokens}
        seen["cost"] = str(result.cost)
        if review:
            seen["result"] = {True: "ok", False: "wrong_verdict", None: "invalid_verdict"}[
                decision(result.text, result.finish_reason)
            ]
        else:
            validate_output(result, source=SOURCE, action=Action.enhance, language=Language.en)
            seen["result"] = "ok"
    except AIError as exc:
        seen["result"] = exc.category if isinstance(exc, ProviderFailure) else exc.code
    finally:
        await provider.aclose()
    seen["ms"] = round((time.monotonic() - started) * 1000)
    return {"model": route.model, "role": role, **seen}


async def check(settings: Settings, review: bool) -> int:
    if settings.app_env != "development" or not settings.development_routes:
        raise SystemExit("Requires AI_APP_ENV=development and AI_DEVELOPMENT_ROUTES.")
    # Endpoints run in parallel. Models that share an endpoint take turns to avoid a self-made limit.
    groups: dict[str, list[tuple[Admission, str]]] = defaultdict(list)
    for role in ("generation", "classification")[: 2 if review else 1]:
        for policy in settings.development_routes:
            if role in policy.roles:
                route = Admission(settings, policy.model)
                route.policy = policy
                if not route.eligible():
                    raise SystemExit(f"{policy.model} is not eligible. Check the key and provider settings.")
                groups[policy.endpoint].append((route, role))

    async def run(group: list[tuple[Admission, str]]) -> list[bool]:
        passed = []
        for route, role in group:
            result = await attempt(settings, route, role)
            print(json.dumps(result), flush=True)
            passed.append(result["result"] == "ok")
        return passed

    results = await asyncio.gather(*(run(group) for group in groups.values()))
    return 0 if all(all(group) for group in results) else 1


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review", action="store_true", help="Also check each reviewer route.")
    args = parser.parse_args()
    raise SystemExit(asyncio.run(check(get_settings(), args.review)))


if __name__ == "__main__":
    main()
