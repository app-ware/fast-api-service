# ruff: noqa: S101 -- executable synthetic test suite
"""Run the Nest contract or an isolated Angular workflow against loopback FastAPI.
Invoke with python -m scripts.contract --nursery <checkout> from the FastAPI root.
"""

import argparse
import asyncio
import json
import os
import secrets
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import httpx
import uvicorn

from app.main import create_app
from app.provider import OpenAICompatibleProvider
from tests.conftest import SERVICE_KEY, make_settings
from tests.test_expansion import route

FIXTURE = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "openrouter.synthetic.json"


def browser_messages() -> list[list[dict[str, str]]]:
    """Only the five fabricated browser cases may reach an external provider."""
    from app.classifier import classifier_messages
    from app.context import GenerationContext
    from app.fields import FIELD_PROFILES, FieldId, Language
    from app.grounding import grounded_choices
    from app.prompts import build_draft_messages

    reviewed = json.loads(FIXTURE.read_text(encoding="utf8"))
    # Masked Enhance and French translation already verified by the ordinary contract.
    allowed = [reviewed[0]["messages"], reviewed[2]["messages"]]
    for field, details in (
        (FieldId.remarks, {"actor": "student", "moodMorning": "happy"}),
        (FieldId.event_description, {"actor": "center", "hasTitle": True, "hasDate": True}),
        (FieldId.album_notification, {"actor": "center", "hasAlbumName": True, "sendPush": True}),
    ):
        context = GenerationContext.model_validate(details)
        context.validate_policy(field)
        choices = grounded_choices(field, context, Language.en)
        allowed.append(build_draft_messages(FIELD_PROFILES[field], context, Language.en, choices))
        for candidate in choices:
            allowed.append(
                classifier_messages(
                    field=field.value,
                    action="draft",
                    language="en",
                    source="",
                    context=context.root,
                    candidate=candidate,
                )
            )
    return allowed


async def verify_browser_request(request: httpx.Request) -> None:
    from scripts.evaluate_free_models import MODELS, URL

    payload = json.loads(request.content)
    route = payload["provider"]
    if (
        request.method != "POST"
        or str(request.url) != URL
        or payload.get("model") not in MODELS
        or payload["messages"] not in browser_messages()
        or not isinstance(route.get("only"), list)
        or len(route["only"]) != 1
        or route.get("require_parameters") is not True
        or route.get("zdr") is not True
        or route.get("data_collection") != "deny"
        or route.get("allow_fallbacks") is not False
        or route.get("max_price") != {"prompt": 0, "completion": 0, "request": 0}
    ):
        raise RuntimeError("Blocked outbound request outside the synthetic browser contract.")


def run(nursery: Path, *, record: bool = False, ui: str | None = None, manual: bool = False) -> int:
    interactive = ui == "mock-interactive"
    if interactive and record:
        raise SystemExit("Interactive mock cannot record provider payloads.")
    if manual and (record or ui not in ("mock", "live")):
        raise SystemExit("Manual testing requires --ui mock or --ui live without recording.")
    with tempfile.TemporaryDirectory() as scratch, socket.socket() as sock:
        log = Path(scratch) / "synthetic.jsonl"
        log.touch()

        def handler(request: httpx.Request) -> httpx.Response:
            assert (
                request.method == "POST"
                and str(request.url) == "https://openrouter.ai/api/v1/chat/completions"
            )
            assert request.headers["Authorization"] == "Bearer provider-key"
            body = json.loads(request.content)
            review = body["model"] == judge.model
            assert body["provider"] == {
                "data_collection": "deny",
                "zdr": True,
                "only": ["test-review" if review else "test-endpoint"],
                "allow_fallbacks": False,
                "require_parameters": True,
                "max_price": {"prompt": 0, "completion": 0, "request": 0},
            }
            assert body["model"] in ("test/model:free", judge.model) and set(body) == {
                "model",
                "messages",
                "provider",
                "max_tokens",
                "temperature",
                "stream",
            }
            assert body["stream"] is False and body["temperature"] == (0 if review else 0.3)
            assert [m["role"] for m in body["messages"]] == ["system", "user"]
            assert all(
                v not in str(body)
                for v in ["Zorahna", "Bexley", "studentId", "classId", "reportId", "2026-11-29"]
            )
            with log.open("a", encoding="utf8") as file:
                print(json.dumps(body), file=file)
            text = body["messages"][1]["content"]
            out = "[CHILD] read a story with [CHILD_1]."
            if "Arabic" in text:
                out = "قرأ [CHILD] و[CHILD_1] قصة معاً."
            if "French" in text:
                out = "[CHILD] et [CHILD_1] ont lu une histoire ensemble."
            if "moodMorning" in text:
                out = "[CHILD] was happy this morning and ate half of lunch."
            if "E2E-ADD-NUMBER" in text:
                out = "[CHILD] read 777 stories."
            if "[EVENT_TITLE]" in text:
                out = "Join [EVENT_TITLE] on [EVENT_DATE]."
            if "[ALBUM_NAME]" in text:
                out = "See [ALBUM_NAME]."
            if review:
                evidence = json.loads(text)
                assert evidence["action"] == "draft" and evidence["source"] == ""
                assert evidence["language"] == "en"
                out = "YES"
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": out}, "finish_reason": "stop"}],
                    "usage": {"cost": 0},
                },
            )

        service_key = SERVICE_KEY
        if ui == "live":
            from app.config import Settings
            from app.logging_config import configure_logging
            from scripts.local_writing import check_live

            if (
                record
                or os.getenv("NODE_ENV") != "development"
                or os.getenv("ICARE_LOCAL_WRITING") != "live-synthetic"
            ):
                raise SystemExit("Live UI requires explicit local development and cannot record payloads.")
            service_key = secrets.token_urlsafe(32)
            dev = Settings(internal_api_key=service_key)
            if dev.app_env != "development":
                raise SystemExit("Development only.")
            live = asyncio.run(check_live(dev))
            client = httpx.AsyncClient(
                trust_env=False, follow_redirects=False, event_hooks={"request": [verify_browser_request]}
            )
            provider = OpenAICompatibleProvider(live, client)
            if not provider.classifier or not provider.classifier.eligible():
                raise SystemExit("Independent, eligible classifier approval required.")
            configure_logging()
            app = create_app(live, provider)
        elif ui:
            from scripts.local_writing import LocalWriting

            class CheckedFixture(LocalWriting):
                async def complete(self, messages, **kwargs):
                    if messages not in browser_messages():
                        raise RuntimeError("Unexpected synthetic browser prompt.")
                    return await super().complete(messages, **kwargs)

            client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
            dev = make_settings(app_env="development", provider_model="", provider_api_key=None)
            if interactive:
                # In-process fixture only. This tab allows unscripted edits, with no inference client.
                app = create_app(dev, LocalWriting(), local_mock=True)
            else:
                app = create_app(dev, CheckedFixture(), local_mock=True) if ui == "mock" else create_app(dev)
        else:
            judge = route().model_copy(update={"model": "test/judge:free", "endpoint": "test-review"})
            settings = make_settings(
                app_env="development",
                route_approval=route(),
                classifier_model=judge.model,
                classifier_approval=judge,
            )
            client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
            app = create_app(settings, OpenAICompatibleProvider(settings, client))
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(app, log_level="critical", access_log=False))

        async def serve():
            async with client:
                await server.serve(sockets=[sock])

        thread = threading.Thread(target=lambda: asyncio.run(serve()), daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            if not server.started:
                raise RuntimeError("Loopback test server unavailable")
            env = dict(
                {
                    k: v
                    for k, v in os.environ.items()
                    if k.upper()
                    in {
                        "SYSTEMROOT",
                        "WINDIR",
                        "TEMP",
                        "TMP",
                        "LOCALAPPDATA",
                        "APPDATA",
                        "USERPROFILE",
                        "PATH",
                        "PATHEXT",
                        "COMSPEC",
                        "PROGRAMFILES",
                        "SYSTEMDRIVE",
                        "HOMEDRIVE",
                        "HOMEPATH",
                        "NUMBER_OF_PROCESSORS",
                    }
                },
                AI_E2E_UI=ui or "",
                AI_E2E_MANUAL="1" if manual else "",
                AI_E2E_URL=f"http://127.0.0.1:{sock.getsockname()[1]}",
                AI_E2E_KEY=service_key,
                AI_E2E_PROVIDER_LOG=str(log),
                NO_PROXY="127.0.0.1,localhost",
            )
            node = shutil.which("node")
            if not node:
                raise SystemExit("Node.js is required")
            result = subprocess.run(  # noqa: S603 -- fixed arguments, trusted local checkout
                [
                    node,
                    "node_modules/jest/bin/jest.js",
                    "--runInBand",
                    *(["-t", "routed Daily Report"] if ui else []),
                    "--runTestsByPath",
                    "src/modules/ai/ai.contract.e2e.spec.ts",
                ],
                cwd=nursery,
                env=env,
                timeout=7350 if interactive else (390 if manual else (210 if ui == "live" else 150)),
                check=False,
            )
            if result.returncode:
                return 1
            if ui:
                print(f"Browser mode: {ui}. Report writes intercepted.")
                return 0
            requests = [json.loads(line) for line in log.read_text(encoding="utf8").splitlines()]
            print("Intercepted synthetic requests:", len(requests))
            if len(requests) != 10 or sum(r["model"] == judge.model for r in requests) != 3:
                raise SystemExit(
                    "Expected seven generation requests and three classifier requests including Event and Album. Verify the Nursery checkout "
                    "against the 25-placement manifest with scripts/sync_fields.py."
                )
            if record:
                FIXTURE.parent.mkdir(parents=True, exist_ok=True)
                FIXTURE.write_text(
                    json.dumps(requests, ensure_ascii=False, indent=2) + "\n", encoding="utf8", newline="\n"
                )
                print("Recorded synthetic fixture. Review every message before accepting this change.")
            elif json.loads(FIXTURE.read_text(encoding="utf8")) != requests:
                raise SystemExit("Outbound JSON differs from the reviewed synthetic fixture")
            else:
                print(
                    "All seven generation and three classification JSON bodies match the synthetic fixture."
                )
            return 0
        finally:
            server.should_exit = True
            thread.join(5)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--nursery", required=True, type=Path)
    parser.add_argument(
        "--record-synthetic", action="store_true", help="Replace the local test fixture for review"
    )
    parser.add_argument(
        "--ui",
        choices=["mock", "mock-interactive", "offline", "live"],
        help="Exercise the local Angular development server with synthetic identity and data.",
    )
    parser.add_argument(
        "--manual", action="store_true", help="Open Chrome for guided synthetic Daily Report actions."
    )
    args = parser.parse_args()
    raise SystemExit(run(args.nursery, record=args.record_synthetic, ui=args.ui, manual=args.manual))
