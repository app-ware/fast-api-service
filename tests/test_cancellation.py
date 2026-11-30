"""Caller disconnects cancel in-flight work; completed work is returned normally."""

import asyncio

import pytest

from app.assist import ClientDisconnected, run_unless_disconnected


def test_returns_the_result_when_the_caller_stays() -> None:
    async def work() -> str:
        await asyncio.sleep(0.01)
        return "done"

    async def connected() -> bool:
        return False

    assert asyncio.run(run_unless_disconnected(work(), connected, poll_seconds=0.005)) == "done"


def test_cancels_the_work_when_the_caller_disconnects() -> None:
    state = {"cancelled": False, "finished": False}

    async def slow_provider_call() -> str:
        try:
            await asyncio.sleep(5)
            state["finished"] = True
            return "late"
        except asyncio.CancelledError:
            state["cancelled"] = True
            raise

    checks = {"n": 0}

    async def disconnects_on_second_check() -> bool:
        checks["n"] += 1
        return checks["n"] >= 2

    async def scenario() -> None:
        with pytest.raises(ClientDisconnected):
            await run_unless_disconnected(
                slow_provider_call(), disconnects_on_second_check, poll_seconds=0.01
            )

    asyncio.run(scenario())
    assert state == {"cancelled": True, "finished": False}


def test_errors_from_the_work_propagate() -> None:
    async def failing() -> str:
        raise ValueError("boom")

    async def connected() -> bool:
        return False

    with pytest.raises(ValueError):
        asyncio.run(run_unless_disconnected(failing(), connected, poll_seconds=0.005))
