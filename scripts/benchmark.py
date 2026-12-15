"""Synthetic Nest-independent FastAPI benchmark. Real HTTP serialization with mock transport."""

import asyncio
import json
import statistics
import time

import httpx

from app.main import create_app
from app.provider import OpenAICompatibleProvider
from tests.conftest import AUTH, body, make_settings
from tests.test_expansion import route


async def benchmark() -> None:
    peak = 0
    active = 0
    calls = 0

    async def answer(request: httpx.Request) -> httpx.Response:
        nonlocal peak, active, calls
        active += 1
        calls += 1
        peak = max(peak, active)
        try:
            await asyncio.sleep(0.05)
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": "[CHILD] read a story."}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 20, "completion_tokens": 6, "cost": 0},
                },
            )
        finally:
            active -= 1

    approval = route().model_copy(update={"concurrent": 10, "rpm": 1000, "daily": 1000})
    settings = make_settings(route_approval=approval)
    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
        app = create_app(settings, OpenAICompatibleProvider(settings, http))
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://synthetic"
        ) as client:

            async def run() -> tuple[float, bool]:
                start = time.monotonic()
                response = await client.post("/internal/v1/text/assist", json=body(), headers=AUTH)
                return time.monotonic() - start, response.status_code == 200 and response.json().get(
                    "text"
                ) == "[CHILD] read a story."

            results = []
            for _ in range(100):
                results.extend(await asyncio.gather(*(run() for _ in range(10))))
    p95 = statistics.quantiles([r[0] for r in results], n=100)[94]
    passed = sum(ok for _, ok in results)
    print(
        json.dumps(
            dict(provider="synthetic", latency_ms=50, calls=calls, valid=passed, peak=peak, p95_seconds=p95)
        )
    )
    if p95 > 8 or passed < 990 or peak != 10 or calls != 1000:
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(benchmark())
