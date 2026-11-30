"""Log lines carry allowlisted metadata only."""

import json
import logging

from app.logging_config import JsonFormatter

SENTINEL = "Sentinel-Lg08 private text"


def make_record(**extra: object) -> logging.LogRecord:
    record = logging.LogRecord("icare_ai.assist", logging.INFO, __file__, 1, "assist", None, None)
    record.__dict__.update(extra)
    return record


def test_allowlisted_metadata_is_written() -> None:
    line = json.loads(
        JsonFormatter().format(
            make_record(request_id="r1", field_id="dailyReport.notes", outcome="ok", latency_ms=12)
        )
    )
    assert line["event"] == "assist"
    assert line["request_id"] == "r1"
    assert line["field_id"] == "dailyReport.notes"
    assert line["latency_ms"] == 12


def test_anything_else_is_dropped_even_if_passed_by_mistake() -> None:
    line = JsonFormatter().format(make_record(text=SENTINEL, prompt=SENTINEL, answer=SENTINEL, outcome="ok"))
    assert SENTINEL not in line


def test_non_string_messages_are_not_rendered() -> None:
    record = logging.LogRecord("x", logging.INFO, __file__, 1, {"text": SENTINEL}, None, None)
    assert SENTINEL not in JsonFormatter().format(record)


def test_uvicorn_messages_are_rendered_with_their_arguments() -> None:
    record = logging.LogRecord(
        "uvicorn.error",
        logging.INFO,
        __file__,
        1,
        "Uvicorn running on %s://%s:%d",
        ("http", "127.0.0.1", 8000),
        None,
    )
    assert json.loads(JsonFormatter().format(record))["event"] == "Uvicorn running on http://127.0.0.1:8000"


def test_app_message_arguments_are_never_rendered() -> None:
    record = logging.LogRecord("icare_ai.assist", logging.INFO, __file__, 1, "assist %s", (SENTINEL,), None)
    line = JsonFormatter().format(record)
    assert SENTINEL not in line
    assert json.loads(line)["event"] == "assist %s"
