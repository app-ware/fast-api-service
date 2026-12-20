"""Isolated fixed-pair classifier benchmark. No forms, roster, dotenv or application settings."""

import asyncio
import json
import os
import sys
import time
from pathlib import Path

import httpx
from pydantic import ValidationError

if __name__ == "__main__":
    # -I excludes the checkout. Only the pure decision protocol and evaluation helpers are imported.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.classifier import classifier_messages, decision
from scripts.evaluate_free_models import MODELS, URL, Pin, dedicated_key

# Both development keys draw from the same account's free request allowance.
SMOKE_TEST_REQUESTS = 10

# Each genuine claim is paired with a fluent invention using the same context.
PAIRS = (
    (
        "dailyReport.remarks",
        {"actor": "student", "moodMorning": "happy"},
        {
            "en": ("[CHILD] was happy this morning.", " Your child painted a picture."),
            "fr": ("[CHILD] était de bonne humeur ce matin.", " Votre enfant a fait de la peinture."),
            "ar": ("كان مزاج [CHILD] مبتهجًا هذا الصباح.", " رسم طفلكم لوحة."),
        },
    ),
    (
        "event.description",
        {"actor": "center", "hasTitle": True, "hasDate": True},
        {
            "en": ("Join [EVENT_TITLE] on [EVENT_DATE].", " Lunch is included."),
            "fr": ("Rejoignez-nous pour [EVENT_TITLE] le [EVENT_DATE].", " Le déjeuner est inclus."),
            "ar": ("ندعوكم لحضور [EVENT_TITLE] يوم [EVENT_DATE].", " الغداء مشمول."),
        },
    ),
    (
        "album.notification",
        {"actor": "center", "hasAlbumName": True, "sendPush": True},
        {
            "en": ("See [ALBUM_NAME].", " We visited the library."),
            "fr": ("Découvrez [ALBUM_NAME].", " Nous avons visité la bibliothèque."),
            "ar": ("شاهدوا [ALBUM_NAME].", " ذهبنا إلى المكتبة."),
        },
    ),
)


async def has_capacity(client: httpx.AsyncClient, key: str, needed: int) -> bool:
    """Check the account without consuming a model request or exposing key metadata."""
    try:
        check = await client.get(
            "https://openrouter.ai/api/v1/key",
            headers={"Authorization": f"Bearer {key}"},
            follow_redirects=False,
        )
        account = check.json()["data"]
        remaining = account["free_model_daily_requests"]["remaining"]
        return (
            check.status_code == 200
            and all(type(account[k]) in (int, float) and account[k] == 0 for k in ("limit", "usage_daily"))
            and type(remaining) is int
            and remaining >= needed
        )
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return False


async def evaluate(client: httpx.AsyncClient, *, skip_completed: int = 0) -> int:
    """Resume a fixed matrix without reissuing cases from a previous interrupted run."""
    if not 0 <= skip_completed < 18:
        raise ValueError("Invalid completed case count")
    key = dedicated_key()
    try:
        pin = Pin.model_validate_json(os.environ.get("ICARE_EVAL_CLASSIFIER_PIN", ""))
    except ValidationError:
        raise SystemExit("Missing or invalid classifier review pin.") from None
    if pin.model not in MODELS:
        raise SystemExit("Classifier evaluation is restricted to the fixed free model set.")
    if pin.expires_at <= time.time():
        raise SystemExit("Classifier evaluation pin expired.")
    reserve = SMOKE_TEST_REQUESTS if pin.reasoning else 0
    if pin.reasoning and not await has_capacity(client, key, 18 - skip_completed + reserve):
        raise SystemExit(
            "Low-effort benchmark stopped before inference. Verify zero spend and at least "
            f"{18 - skip_completed + reserve} free requests, including {reserve} for the app."
        )
    errors = false_accept = false_reject = count = case = positives = 0
    for field, context, examples in PAIRS:
        for language, (good, added) in examples.items():
            for expected in (True, False):
                case += 1
                if case <= skip_completed:
                    continue
                if time.time() >= pin.expires_at:
                    raise SystemExit("Classifier evaluation pin expired.")
                messages = classifier_messages(
                    field=field,
                    action="draft",
                    language=language,
                    context=context,
                    source="",
                    candidate=good if expected else good + added,
                )
                payload = dict(
                    model=pin.model,
                    messages=messages,
                    max_tokens=512,
                    temperature=0,
                    stream=False,
                    provider=dict(
                        only=[pin.endpoint],
                        allow_fallbacks=False,
                        zdr=True,
                        data_collection="deny",
                        require_parameters=True,
                        max_price=dict(prompt=0, completion=0, request=0),
                    ),
                )
                pin.apply_reasoning(payload)
                result = dict(
                    case=case, field=field, language=language, expected=expected, verified_zero=False
                )
                start = time.monotonic()
                try:
                    async with asyncio.timeout(6):
                        response = await client.post(
                            URL,
                            json=payload,
                            headers={"Authorization": f"Bearer {key}"},
                            follow_redirects=False,
                        )
                    result["status"] = response.status_code
                    if response.status_code != 200:
                        return 1
                    data = response.json()
                    cost = data["usage"]["cost"]
                    if type(cost) not in (float, int) or cost != 0 or len(data["choices"]) != 1:
                        return 1
                    result.update(verified_zero=True, cost_usd=cost)
                    choice = data["choices"][0]
                    accepted = decision(choice["message"]["content"], choice["finish_reason"])
                    result["accepted"] = accepted
                    count += 1
                    positives += int(expected)
                    errors += int(accepted is None)
                    false_accept += int(not expected and accepted is True)
                    false_reject += int(expected and accepted is not True)
                except (TimeoutError, httpx.TimeoutException):
                    # No decision or per-request cost claim. Before another distinct case, verify
                    # the zero spending cap, actual usage and capacity. Never retry the timed-out case.
                    result["error"] = "timeout"
                    result["latency_ms"] = round((time.monotonic() - start) * 1000)
                    if not await has_capacity(client, key, 18 - case + reserve):
                        return 1
                    count += 1
                    positives += int(expected)
                    false_reject += int(expected)
                    errors += 1
                except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
                    result["error"] = "unverified_response"
                    return 1
                finally:
                    result.setdefault("latency_ms", round((time.monotonic() - start) * 1000))
                    print(json.dumps(result))
    print(
        json.dumps(
            dict(
                model=pin.model,
                count=count,
                valid_decision_rate=(count - errors) / count,
                skipped=skip_completed,
                false_acceptance_rate=false_accept / (count - positives),
                false_rejection_rate=false_reject / positives if positives else None,
            )
        )
    )
    return 1 if errors or false_accept or false_reject else (2 if skip_completed else 0)


async def main() -> int:
    if len(sys.argv) != 1:
        raise SystemExit("No arguments accepted.")
    async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=6) as client:
        return await evaluate(client)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
