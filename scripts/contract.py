# ruff: noqa: S101 -- executable synthetic test suite
"""Run the real Nest HTTP contract against loopback FastAPI and a recording HTTP transport.
Invoke with python -m scripts.contract --nursery <checkout> from the FastAPI root.
"""

import argparse
import json
import os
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


def run(nursery: Path, *, record: bool = False) -> int:
    settings = make_settings(route_approval=route())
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
            assert body["provider"] == {
                "data_collection": "deny",
                "zdr": True,
                "only": ["test-endpoint"],
                "allow_fallbacks": False,
                "require_parameters": True,
                "max_price": {"prompt": 0, "completion": 0, "request": 0},
            }
            assert body["model"] == "test/model" and set(body) == {
                "model",
                "messages",
                "provider",
                "max_tokens",
                "temperature",
                "stream",
            }
            assert body["stream"] is False and body["temperature"] == 0.3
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
                out = "The student was happy this morning and ate half of lunch."
            if "E2E-ADD-NUMBER" in text:
                out = "[CHILD] read 777 stories."
            if "[EVENT_TITLE]" in text:
                out = "Join [EVENT_TITLE] on [EVENT_DATE]."
            if "[ALBUM_NAME]" in text:
                out = "See [ALBUM_NAME]."
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": out}, "finish_reason": "stop"}],
                    "usage": {"cost": 0},
                },
            )

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        app = create_app(settings, OpenAICompatibleProvider(settings, client))
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(app, log_level="critical", access_log=False))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            if not server.started:
                raise RuntimeError("Loopback test server unavailable")
            env = dict(
                os.environ,
                AI_E2E_URL=f"http://127.0.0.1:{sock.getsockname()[1]}",
                AI_E2E_KEY=SERVICE_KEY,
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
                    "--runTestsByPath",
                    "src/modules/ai/ai.contract.e2e.spec.ts",
                ],
                cwd=nursery,
                env=env,
                timeout=150,
                check=False,
            )
            requests = [json.loads(line) for line in log.read_text(encoding="utf8").splitlines()]
            print("Intercepted synthetic requests:", len(requests))
            if result.returncode or len(requests) != 7:
                return 1
            if record:
                FIXTURE.parent.mkdir(parents=True, exist_ok=True)
                FIXTURE.write_text(
                    json.dumps(requests, ensure_ascii=False, indent=2) + "\n", encoding="utf8", newline="\n"
                )
                print("Recorded synthetic fixture. Review every message before accepting this change.")
            elif json.loads(FIXTURE.read_text(encoding="utf8")) != requests:
                raise SystemExit("Outbound JSON differs from the reviewed synthetic fixture")
            else:
                print("All seven outbound JSON bodies match the synthetic fixture.")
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
    args = parser.parse_args()
    raise SystemExit(run(args.nursery, record=args.record_synthetic))
