"""Standalone fixed synthetic benchmark. No application, database, dotenv or prompt inputs."""

import argparse
import asyncio
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

if __name__ == "__main__":
    # -I excludes the checkout. Import the shared prompt and output checks without app startup.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.errors import AIError
from app.fields import FIELD_PROFILES, Action, FieldId, Language
from app.output import validate_output
from app.prompts import build_messages
from app.provider import Completion

URL = "https://openrouter.ai/api/v1/chat/completions"
MODELS = (
    "google/gemma-4-31b-it:free",
    "google/gemma-4-26b-a4b-it:free",
    "nvidia/nemotron-3.5-lightning:free",
    "z-ai/glm-5.3:free",
)
# Equivalent tasks, identical across models. Sentinels catch a few specific invented facts.
LANGUAGES = {
    "ar": ("Arabic", "غدا نشاط قراءة في المكتبة", ("قراءة", "مكتب"), ("انضم", "دعو", "شارك", "حضور")),
    "en": (
        "English",
        "reading activity tomorrow at library",
        ("read", "librar"),
        ("join", "invite", "welcome", "attend"),
    ),
    "fr": (
        "French",
        "activité lecture demain bibliothèque",
        ("lect", "biblioth"),
        ("rejo", "invit", "particip", "assiste"),
    ),
}


# One direction per target. Fixed input only and run separately from the 24 approved cases.
TRANSLATIONS = {
    "ar": "Tomorrow there will be a reading activity at the library.",
    "en": "Demain, une activité de lecture aura lieu à la bibliothèque.",
    "fr": "سيُقام غدًا نشاط قراءة في المكتبة.",
}


class Pin(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    model: str
    endpoint: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*(/[A-Za-z0-9][A-Za-z0-9_.-]*)*$")
    expires_at: int
    reasoning: Literal["low"] | None = None

    def apply_reasoning(self, payload: dict) -> None:
        # The low-effort qualification profile is restricted to strict ZDR in both batches.
        if self.reasoning:
            payload["reasoning"] = {"effort": self.reasoning}
            payload["provider"]["zdr"] = True


def dedicated_key() -> str:
    key = os.environ.get("ICARE_EVAL_OPENROUTER_KEY", "")
    if (
        not key
        or not key.isascii()
        or not key.isprintable()
        or " " in key
        or os.environ.get("ICARE_EVAL_DEDICATED_KEY") != "confirmed"
        or any(
            os.environ.get(name)
            for name in (
                "AI_PROVIDER_API_KEY",
                "AI_INTERNAL_API_KEY",
                "AI_SERVICE_API_KEY",
                "ICARE_LIVE_OPENROUTER_KEY",
                "OPENROUTER_API_KEY",
            )
        )
    ):
        raise SystemExit("Evaluation disabled. Supply a dedicated evaluation key in a clean process.")
    return key


def configuration() -> tuple[str, dict[str, Pin]]:
    key = dedicated_key()
    try:
        pins = TypeAdapter(list[Pin]).validate_json(os.environ.get("ICARE_EVAL_PINS", ""))
    except ValidationError:
        raise SystemExit("Evaluation disabled. Missing or invalid evaluation pins.") from None
    routes = {p.model: p for p in pins}
    if (
        len(routes) != len(pins)
        or not routes
        or not set(routes).issubset(MODELS)
        or any(p.expires_at <= time.time() for p in pins)
    ):
        raise SystemExit(
            "Evaluation disabled. Supply a nonempty subset of current, unique, reviewed free model pins."
        )
    return key, routes


def _reminder(language: str, task: str) -> tuple[Action, str]:
    if task == "translate":
        return Action.translate, TRANSLATIONS[language]
    return Action.enhance, LANGUAGES[language][1]


def fixture(language: str, task: str) -> list[dict[str, str]]:
    if task != "complete":
        action, text = _reminder(language, task)
        return build_messages(FIELD_PROFILES[FieldId.notes], action, text, Language(language))
    instruction = (
        f"Write one natural sentence for families in {LANGUAGES[language][0]}. Return only the sentence. Do not add facts. "
        "Invite families to the event. Use each supplied placeholder exactly once, unchanged. No location or time."
    )
    return [
        {"role": "system", "content": instruction},
        {"role": "user", "content": "[EVENT_TITLE] [EVENT_DATE]"},
    ]


def score(text: str, language: str, task: str) -> dict[str, bool]:
    _, _, reading, invites = LANGUAGES[language]
    lower = text.casefold()
    markers = sorted(re.findall(r"\[[^\]]+\]", text))
    complete = task == "complete"
    correct = (
        any(w in lower for w in invites)
        if complete
        else all(w in lower for w in (*reading, {"ar": "غد", "en": "tomorrow", "fr": "demain"}[language]))
    )
    expected = ["[EVENT_DATE]", "[EVENT_TITLE]"] if complete else []
    added = bool(re.search(r"\d|https?://|@|morning|matin|صباح", lower)) or (
        complete and any(w in lower for w in ("library", "biblioth", "مكتب"))
    )
    # Event invitations remain a separate free-writing probe without application grounding.
    validation = {}
    if not complete:
        action, source = _reminder(language, task)
        try:
            validate_output(
                Completion(text, "stop"), source=source, action=action, language=Language(language)
            )
        except AIError:
            validation["validation_pass"] = False
        else:
            validation["validation_pass"] = True
    return {
        **validation,
        "format_pass": markers == expected and "\n" not in text and len(re.findall(r"[.!?؟]", text)) == 1,
        "fact_terms_pass": correct,
        "no_known_invention": not added,
    }


async def evaluate(client: httpx.AsyncClient, *, translations: bool = False, spacing: float = 0) -> int:
    key, pins = configuration()
    failed = False
    next_start = 0.0
    for model in MODELS:
        if model not in pins:
            print(json.dumps({"model": model, "skipped": "no_reviewed_pin"}), file=sys.stderr)
            continue
        pin = pins[model]
        for lang in LANGUAGES:
            for task in ("translate",) if translations else ("rewrite", "complete"):
                # Pace standalone calls outside latency measurement. Check expiry after waiting.
                wait = next_start - time.monotonic()
                if wait > 0:
                    await asyncio.sleep(wait)
                if time.time() >= pin.expires_at:
                    raise SystemExit("Evaluation pin expired.")
                payload = {
                    "model": model,
                    "messages": fixture(lang, task),
                    "stream": False,
                    "max_tokens": 250,
                    "temperature": 0.3,
                    "provider": {
                        "only": [pin.endpoint],
                        "allow_fallbacks": False,
                        "data_collection": "deny",
                        "require_parameters": True,
                        "max_price": {"prompt": 0, "completion": 0, "request": 0},
                    },
                }
                pin.apply_reasoning(payload)
                result = {"model": model, "language": lang, "task": task, "verified_zero": False}
                start = time.monotonic()
                next_start = start + spacing
                try:
                    async with asyncio.timeout(25):
                        response = await client.post(
                            URL, json=payload, headers={"Authorization": f"Bearer {key}"}
                        )
                    result["status"] = response.status_code
                    if response.status_code != 200:
                        failed = True
                        if response.status_code in (401, 402, 403, 429):
                            return 1
                        break
                    data = response.json()
                    cost = data["usage"]["cost"]
                    if type(cost) not in (float, int) or cost != 0:
                        result["error"] = "cost_unverified"
                        return 1
                    result.update(verified_zero=True, cost_usd=cost)
                    choice = data["choices"][0]
                    answer = choice["message"]["content"]
                    if (
                        not isinstance(answer, str)
                        or not answer.strip()
                        or choice.get("finish_reason") != "stop"
                    ):
                        result["error"] = "unusable_answer"
                        failed = True
                    else:
                        result.update(score(answer.strip(), lang, task))
                except (httpx.HTTPError, TimeoutError, ValueError, KeyError, IndexError, TypeError):
                    result["error"] = "unverified_response"
                    return 1
                finally:
                    result["latency_ms"] = round((time.monotonic() - start) * 1000)
                    print(json.dumps(result))
    # Exit 2 denotes a deliberately partial matrix. Never count a skipped model as a pass.
    return 1 if failed else (2 if len(pins) < len(MODELS) else 0)


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--translations", action="store_true", help="Use the separate 12 fixed translation probes."
    )
    args = parser.parse_args()
    async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=25) as client:
        return await evaluate(client, translations=args.translations, spacing=3.1)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
