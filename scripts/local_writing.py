"""Explicit loopback-only mock or live synthetic UI. Never imported by the deployed ASGI entry."""

import argparse
import asyncio
import json
import os
import re
from collections.abc import Callable

import uvicorn
from pydantic import SecretStr
from pydantic_settings import SettingsError

from app.config import Settings
from app.prompts import ACTION_TASKS
from app.provider import Completion, OpenAICompatibleProvider


class LocalWriting:
    """No HTTP client, credentials, route approvals or model access."""

    def require_classifier(self) -> None:
        pass

    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int,
        deadline: float | None = None,
        request_id: str | None = None,
        classifier: bool = False,
        check: Callable[[Completion], None] | None = None,
    ) -> Completion:
        system, user = (m["content"] for m in messages)
        if classifier:
            # Deterministic decision for the constrained fixture only. Actual grounding ran first.
            sample = json.loads(user)
            allowed = sample["action"] == "draft" and bool(sample["candidate"]) and not sample["source"]
            return Completion("YES" if allowed else "NO", "stop")
        if "Options: " in system:
            options = json.loads(system.rsplit("Options: ", 1)[1])
            return Completion(options[0], "stop")
        source, task = user.removeprefix("<staff_text>\n").rsplit("\n</staff_text>\n\nTask: ", 1)
        language = next(
            i for i, label in enumerate(("English", "French", "Arabic")) if f"Write in {label}." in system
        )
        if task.startswith("Translate"):
            markers = " ".join(re.findall(r"\[[A-Z_0-9]+\]|\d+(?::\d+)?(?:\s*[ap]\.?m\b)?", source, re.I))
            sample = ("Sample translation.", "Exemple de traduction.", "مثال على الترجمة.")[language]
            text = f"{markers} {sample}".strip()
        else:
            action = next(a.value for a, instruction in ACTION_TASKS.items() if instruction == task)
            if action == "shorten":
                words = source.split()
                keep = max(1, len(words) // 2)
                text = " ".join(w for i, w in enumerate(words) if i < keep or re.search(r"\d|\[", w))
            else:
                # Stable, visibly different samples for testing the editor, not linguistic output.
                label = {
                    "enhance": ("Edited", "Révision", "تحرير"),
                    "warmer": ("Warm", "Chaleureux", "صياغة ودية"),
                    "formal": ("Formal", "Formel", "صياغة رسمية"),
                    "more_detail": ("Detail", "Détail", "تفاصيل"),
                }[action][language]
                text = f"{label} — {source}"
        return Completion(text, "stop")


async def check_live(settings: Settings) -> Settings:
    """Validate the UI profile with the real admission rules, without sending a request."""
    key = os.environ.get("ICARE_LIVE_OPENROUTER_KEY", "")
    if (
        not key
        or not key.isascii()
        or not key.isprintable()
        or " " in key
        or os.getenv("ICARE_EVAL_OPENROUTER_KEY")
        or os.getenv("OPENROUTER_API_KEY")
        or any(
            secret and key == secret.get_secret_value()
            for secret in (settings.internal_api_key, settings.provider_api_key)
        )
    ):
        raise SystemExit("Supply a separate ICARE_LIVE_OPENROUTER_KEY in a clean development process.")
    # Deliberately ignore the regular application key from .env. Never inherit evaluation pins.
    live = settings.model_copy(update={"provider_api_key": SecretStr(key)})
    provider = OpenAICompatibleProvider(live)
    try:
        for route in provider.routes:
            print(route.model, "eligible" if route.eligible() else "ineligible")
        judge = provider.classifier
        review = bool(judge and judge.eligible())
        print("Classifier", live.classifier_model, "eligible" if review else "ineligible")
        if not provider.configured():
            raise SystemExit("No eligible generation route. Check AI_ROUTE_APPROVALS and privacy settings.")
        if not review:
            print("Contextual Complete disabled. Check independent AI_CLASSIFIER_APPROVAL.")
        return live
    finally:
        await provider.aclose()


def main() -> None:
    from app.logging_config import configure_logging
    from app.main import create_app

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="Check configuration without listening or inference."
    )
    args = parser.parse_args()
    mode = os.getenv("ICARE_LOCAL_WRITING")
    try:
        settings = Settings()
    except (ValueError, SettingsError):
        raise SystemExit(
            "Invalid backend settings. Check model IDs, approval JSON and environment."
        ) from None
    if (
        settings.app_env != "development"
        or os.getenv("NODE_ENV") != "development"
        or not settings.internal_api_key
        or mode not in ("synthetic-only", "live-synthetic")
    ):
        raise SystemExit("Requires development, an explicit ICARE_LOCAL_WRITING mode and a service key.")
    configure_logging()
    if mode == "live-synthetic":
        print("LIVE OpenRouter. Isolated fabricated development records only.", flush=True)
        live = asyncio.run(check_live(settings))
        if args.check:
            return
        app = create_app(live)
    else:
        print("MOCK writing and MOCK classification. Synthetic data only. No external inference.", flush=True)
        if args.check:
            return
        isolated = Settings(
            _env_file=None,
            app_env="development",
            internal_api_key=settings.internal_api_key,
            provider_api_key=None,
            route_approvals=[],
            route_approval=None,
            classifier_approval=None,
        )
        app = create_app(isolated, LocalWriting(), local_mock=True)
    uvicorn.run(app, host="127.0.0.1", port=8001, proxy_headers=False, access_log=False)


if __name__ == "__main__":
    main()
